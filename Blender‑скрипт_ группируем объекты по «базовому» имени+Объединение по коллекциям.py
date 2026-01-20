# --------------------------------------------------------------
#  Blender‑скрипт: группируем → создаём коллекции → объединяем
#  (всё предварительно «обнуляем», чтобы не было конфликтов)
# --------------------------------------------------------------
#  Требования: Blender 2.80+ (Python 3)
# --------------------------------------------------------------

import bpy
import re
from collections import defaultdict
from mathutils import Vector

# ==============================================================
# 1️⃣  Функция получения «чистого» базового имени
# ==============================================================

def get_base_name(name: str) -> str:
    """Отбрасывает уникальные суффиксы (._hex, .123, […] и пр.)."""
    name = re.sub(r'\.\d+$', '', name)                     # .071 → ''
    name = re.sub(r'_[0-9a-fA-F]{6,}$', '', name)        # _d823b24 → ''
    name = re.sub(r'\s*\[.*$', '', name)                 #  … [2564715] → ''
    name = name.rstrip(' _')
    return name.strip()


# ==============================================================
# 2️⃣  Группируем объекты → словарь {base_name: [obj,…]}
# ==============================================================

def group_objects_by_base(objs):
    groups = defaultdict(list)
    for obj in objs:
        base = get_base_name(obj.name)
        groups[base].append(obj)
    return groups


# ==============================================================
# 3️⃣  Работа с коллекциями
# ==============================================================

def ensure_collection(name: str):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    return coll


def move_objects_to_collections(groups_dict):
    """Создаёт коллекцию `Group_<base>` и кладёт в неё объекты."""
    for base, objs in groups_dict.items():
        if len(objs) < 2:
            continue          # Одиночные элементы оставляем где есть

        coll = ensure_collection(f'Group_{base}')
        for obj in objs:
            # Убираем из всех остальных коллекций
            for src in list(obj.users_collection):
                if src != coll:
                    src.objects.unlink(obj)
            # И добавляем в нужную
            if obj.name not in coll.objects:
                coll.objects.link(obj)


# ==============================================================
# 4️⃣  ***Подготовка*** объектов к объединению
# ==============================================================

def prepare_object_for_join(obj):
    """Отвязывает, чистит constraints, делает отдельную копию mesh‑data."""
    # 4.1 Открепляем от родителей
    obj.parent = None
    obj.matrix_parent_inverse.identity()

    # 4.2 Удаляем все constraints (Copy Rotation, Limit Location, и пр.)
    for c in list(obj.constraints):
        obj.constraints.remove(c)

    # 4.3 Удаляем все модификаторы, которые могут ссылаться на другие объекты
    for m in list(obj.modifiers):
        # Если модификатор использует другой объект (например, Boolean),
        # просто удаляем – в конечном объекте он нам не нужен.
        obj.modifiers.remove(m)

    # 4.4 Делаем «собственную» mesh‑data, если объект делит её с кем‑то ещё.
    if obj.type == 'MESH' and obj.data.users > 1:
        obj.data = obj.data.copy()


def prepare_meshes_in_collection(coll: bpy.types.Collection):
    """Подготавливает каждый MESH‑объект в коллекции к join."""
    mesh_objs = [o for o in coll.objects if o.type == 'MESH']
    for o in mesh_objs:
        prepare_object_for_join(o)


# ==============================================================
# 5️⃣  Объединяем (join) все меши внутри коллекции
# ==============================================================

def join_meshes_in_collection(coll: bpy.types.Collection):
    """Объединяет все MESH‑объекты внутри `coll` в один объект.
    Возвращает новый объект либо None, если нечего объединять."""
    # 1️⃣ Подготовка
    prepare_meshes_in_collection(coll)

    mesh_objs = [o for o in coll.objects if o.type == 'MESH']
    if len(mesh_objs) < 2:
        return None                     # меньше двух – объединять нечего

    # 2️⃣ Снимаем текущий выбор и выделяем наши объекты
    bpy.ops.object.select_all(action='DESELECT')
    for o in mesh_objs:
        o.select_set(True)

    # Делать первый объект активным – он сохранит имя после join
    bpy.context.view_layer.objects.active = mesh_objs[0]

    # 3️⃣ Объединяем
    bpy.ops.object.join()                # после этого остаётся один активный объект

    # 4️⃣ Переименовываем в «чистый» базовый корень
    result = bpy.context.view_layer.objects.active
    clean_name = coll.name.replace('Group_', '')
    result.name = clean_name

    # 5️⃣ Убираем объект из всех других коллекций (если вдруг попал)
    for c in list(result.users_collection):
        if c != coll:
            c.objects.unlink(result)
    if coll not in result.users_collection:
        coll.objects.link(result)

    return result


def join_all_created_collections(groups_dict):
    """Обходит все коллекции, созданные в шаге 3, и объединяет их."""
    for base, objs in groups_dict.items():
        if len(objs) < 2:
            continue            # коллекцию не создавали
        coll_name = f'Group_{base}'
        coll = bpy.data.collections.get(coll_name)
        if not coll:
            continue

        joined = join_meshes_in_collection(coll)
        if joined:
            print(f'✅ Объединено: {coll_name} → {joined.name}')
        else:
            print(f'⚠️  В коллекции {coll_name} было <2 меша, соединять не пришлось.')


# ==============================================================
# 6️⃣  Параметры (можно менять перед запуском)
# ==============================================================

# Если в сцене ничего не выделено – будем работать со **всеми** объектами.
OBJECTS_TO_PROCESS = (
    bpy.context.selected_objects
    if bpy.context.selected_objects
    else bpy.context.scene.objects
)

DO_GROUP = True   # создавать коллекции и перемещать в них объекты
DO_JOIN  = True   # после группировки сразу объединять меши


# --------------------------------------------------------------
# 7️⃣  Основное тело скрипта
# --------------------------------------------------------------

if __name__ == '__main__':
    # 1️⃣ Составляем группы
    groups = group_objects_by_base(OBJECTS_TO_PROCESS)

    # 2️⃣ Создаём коллекции и перемещаем туда объекты
    if DO_GROUP:
        move_objects_to_collections(groups)
        print(f'\n🗂  Создано коллекций: {sum(1 for b in groups if len(groups[b]) > 1)}\n')

    # 3️⃣ Объединяем внутри каждой коллекции
    if DO_JOIN:
        join_all_created_collections(groups)

    print('\n=== ВСЁ завершено! ===\n')
