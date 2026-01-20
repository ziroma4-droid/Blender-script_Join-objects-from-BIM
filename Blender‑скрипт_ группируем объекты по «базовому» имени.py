# --------------------------------------------------------------
#  Blender‑скрипт: группируем объекты по «базовому» имени
# --------------------------------------------------------------

import bpy
import re
from collections import defaultdict
from mathutils import Vector

# --------------------------------------------------------------
# 1️⃣ Функция, определяющая «корень» имени объекта
# --------------------------------------------------------------
def get_base_name(name: str) -> str:
    """
    Возвращает базовое имя без уникальных суффиксов.
    Охватывает все примеры из вашего сообщения:
        - .123 в конце                → отрезается
        - _hex (>=6 цифр)              → отрезается
        - всё после первого '['  (включая скобки) → отрезается
        - лишние пробелы/подчёркивания в конце → удаляются
    """
    # 1. Отключаем окончание вида .071, .001 и т.п.
    name = re.sub(r'\.\d+$', '', name)

    # 2. Убираем суффикс _d823b24, _0b39070, _04ae40a и др.
    name = re.sub(r'_[0-9a-fA-F]{6,}$', '', name)

    # 3. Обрезаем всё, что начинается с пробела + '[' до конца строки
    #    (включая любые последующие куски вроде _[673627])
    name = re.sub(r'\s*\[.*$', '', name)

    # 4. Удаляем пробелы и подчёркивания в конце строки
    name = name.rstrip(' _')

    return name.strip()


# --------------------------------------------------------------
# 2️⃣ Сборка словаря: базовое имя → список объектов
# --------------------------------------------------------------
def group_objects_by_base(objs):
    """Создаёт словарь {base_name: [obj, obj, …]}."""
    groups = defaultdict(list)
    for obj in objs:
        base = get_base_name(obj.name)
        groups[base].append(obj)
    return groups


# --------------------------------------------------------------
# 3️⃣ Параметры работы скрипта
# --------------------------------------------------------------
# Если в сцене ничего не выделено — обрабатываем все объекты.
objects_to_process = (
    bpy.context.selected_objects
    if bpy.context.selected_objects
    else bpy.context.scene.objects
)

# Что делать с найденными группами?  
#   * True  → собрать в отдельные коллекции  
#   * False → собрать в пустышку‑родителя (Empty)
USE_COLLECTIONS = True
USE_EMPTIES = False   # Поставьте True, если хотите использовать Empty‑объекты


# --------------------------------------------------------------
# 4️⃣ Вспомогательная функция: создаём (или берём) коллекцию
# --------------------------------------------------------------
def ensure_collection(name):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    return coll


# --------------------------------------------------------------
# 5️⃣ Создаём коллекции и перемещаем объекты туда
# --------------------------------------------------------------
def create_collection_groups(groups_dict):
    """Для каждой группы (size>1) создаём коллекцию и кладём в неё объекты."""
    for base, objs in groups_dict.items():
        if len(objs) < 2:
            continue  # одиночные объекты оставляем «как есть»

        coll_name = f'Group_{base}'
        coll = ensure_collection(coll_name)

        for obj in objs:
            # Убираем объект из всех остальных коллекций,
            # чтобы он находился только в целевой.
            for src_coll in list(obj.users_collection):
                if src_coll != coll:
                    src_coll.objects.unlink(obj)
            # Добавляем в целевую (если ещё не в ней)
            if obj.name not in coll.objects:
                coll.objects.link(obj)


# --------------------------------------------------------------
# 6️⃣ Создаём пустышку‑родителя (если выбран такой режим)
# --------------------------------------------------------------
def create_empty_groups(groups_dict):
    """Создаёт пустышку‑родителя с именем группы и делает её родительской."""
    for base, objs in groups_dict.items():
        if len(objs) < 2:
            continue

        empty_name = f'Empty_{base}'
        empty = bpy.data.objects.get(empty_name)
        if empty is None:
            empty = bpy.data.objects.new(empty_name, None)  # тип None → Empty
            empty.empty_display_type = 'PLAIN_AXES'
            bpy.context.scene.collection.objects.link(empty)

        # Позиционируем пустышку в среднем месте всех объектов группы
        if objs:
            avg_loc = sum((o.matrix_world.translation for o in objs), Vector()) / len(objs)
            empty.location = avg_loc

        # Привязываем объекты к пустышке
        for obj in objs:
            obj.parent = empty
            obj.matrix_parent_inverse = empty.matrix_world.inverted()


# --------------------------------------------------------------
# 7️⃣ Основное тело скрипта
# --------------------------------------------------------------
if __name__ == "__main__":
    groups = group_objects_by_base(objects_to_process)

    if USE_COLLECTIONS:
        create_collection_groups(groups)

    if USE_EMPTIES:
        create_empty_groups(groups)

    # ----------------------------------------------------------
    # 8️⃣ Краткий отчёт в системный вывод Blender
    # ----------------------------------------------------------
    print("\n=== Группировка завершена ===")
    for base, objs in groups.items():
        if len(objs) > 1:
            print(f'  Группа «{base}» → {len(objs)} объектов')
    print("=== End ===\n")
