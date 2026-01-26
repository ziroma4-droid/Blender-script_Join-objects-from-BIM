# --------------------------------------------------------------
#  Blender‑скрипт: группируем → создаём коллекции → объединяем
#  (всё предварительно «обнуляем», чтобы не было конфликтов)
# --------------------------------------------------------------
#  Требования: Blender 2.80+ (Python 3)
# --------------------------------------------------------------

import bpy
import re
import os
from collections import defaultdict
from mathutils import Vector
from bpy.props import StringProperty, BoolProperty
from bpy_extras.io_utils import ImportHelper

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
# 2️⃣  Функция получения сигнатуры материалов объекта
# ==============================================================

def get_material_signature(obj) -> tuple:
    """
    Возвращает кортеж имён материалов, назначенных на объект.
    Если материалов нет или объект не mesh, возвращает пустой кортеж.
    Материалы сортируются для консистентности.
    """
    if obj.type != 'MESH' or not obj.data:
        return tuple()
    
    materials = []
    for slot in obj.material_slots:
        if slot.material:
            # Получаем базовое имя материала (на случай, если у материалов тоже есть суффиксы)
            mat_name = get_base_name(slot.material.name)
            if mat_name:  # Добавляем только непустые имена
                materials.append(mat_name)
    
    # Сортируем и возвращаем как кортеж для использования в качестве ключа
    return tuple(sorted(set(materials)))  # set убирает дубликаты


# ==============================================================
# 3️⃣  Группируем объекты → словарь {(base_name, materials): [obj,…]}
# ==============================================================

def group_objects_by_base(objs):
    """
    Группирует объекты по базовому имени И материалам.
    Возвращает словарь, где ключ - это (base_name, material_signature).
    """
    groups = defaultdict(list)
    for obj in objs:
        base = get_base_name(obj.name)
        materials = get_material_signature(obj)
        # Используем комбинацию имени и материалов как ключ
        key = (base, materials)
        groups[key].append(obj)
    return groups


# ==============================================================
# 4️⃣  Работа с коллекциями
# ==============================================================

def ensure_collection(name: str):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    return coll


def move_objects_to_collections(groups_dict):
    """Создаёт коллекцию `Group_<base>` (или `Group_<base>_<materials>`) и кладёт в неё объекты."""
    for key, objs in groups_dict.items():
        if len(objs) < 2:
            continue          # Одиночные элементы оставляем где есть

        base_name, materials = key
        
        # Формируем имя коллекции: базовое имя + материалы (если есть)
        if materials:
            # Если есть материалы, добавляем их к имени коллекции
            mat_str = '_'.join(materials[:3])  # Берём первые 3 материала, чтобы имя не было слишком длинным
            if len(materials) > 3:
                mat_str += f'_+{len(materials)-3}'
            coll_name = f'Group_{base_name}_{mat_str}'
        else:
            coll_name = f'Group_{base_name}'
        
        coll = ensure_collection(coll_name)
        for obj in objs:
            # Убираем из всех остальных коллекций
            for src in list(obj.users_collection):
                if src != coll:
                    src.objects.unlink(obj)
            # И добавляем в нужную
            if obj.name not in coll.objects:
                coll.objects.link(obj)


# ==============================================================
# 5️⃣  ***Подготовка*** объектов к объединению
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
# 6️⃣  Объединяем (join) все меши внутри коллекции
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
    for key, objs in groups_dict.items():
        if len(objs) < 2:
            continue            # коллекцию не создавали
        
        base_name, materials = key
        
        # Формируем имя коллекции так же, как в move_objects_to_collections
        if materials:
            mat_str = '_'.join(materials[:3])
            if len(materials) > 3:
                mat_str += f'_+{len(materials)-3}'
            coll_name = f'Group_{base_name}_{mat_str}'
        else:
            coll_name = f'Group_{base_name}'
        
        coll = bpy.data.collections.get(coll_name)
        if not coll:
            continue

        joined = join_meshes_in_collection(coll)
        if joined:
            print(f'✅ Объединено: {coll_name} → {joined.name}')
        else:
            print(f'⚠️  В коллекции {coll_name} было <2 меша, соединять не пришлось.')


# ==============================================================
# 7️⃣  Удаление parent связей
# ==============================================================

def remove_all_parents(objects):
    """
    Удаляет все parent связи у объектов.
    """
    removed_count = 0
    for obj in objects:
        if obj.parent is not None:
            # Сохраняем трансформацию перед удалением parent
            matrix_world = obj.matrix_world.copy()
            # Удаляем parent
            obj.parent = None
            obj.matrix_parent_inverse.identity()
            # Восстанавливаем трансформацию
            obj.matrix_world = matrix_world
            removed_count += 1
    
    if removed_count > 0:
        print(f"✅ Удалено parent связей: {removed_count}")
    return removed_count


# ==============================================================
# 7️⃣  Импорт FBX с улучшенной поддержкой материалов
# ==============================================================

def import_fbx_with_materials(filepath: str):
    """
    Импортирует FBX файл с улучшенной поддержкой материалов и текстур.
    После импорта создаёт коллекцию с именем файла и перемещает туда объекты.
    """
    # Сохраняем текущее состояние сцены
    old_objects = set(bpy.context.scene.objects)
    old_materials = set(bpy.data.materials)
    old_images = set(bpy.data.images)
    
    # Нормализуем путь к файлу
    if not os.path.isabs(filepath):
        filepath = os.path.abspath(filepath)
    
    if not os.path.exists(filepath):
        print(f"❌ Файл не найден: {filepath}")
        return None
    
    # Проверяем, что файл доступен для чтения
    if not os.access(filepath, os.R_OK):
        print(f"❌ Файл недоступен для чтения: {filepath}")
        return None
    
    # Проверяем размер файла (не должен быть пустым)
    file_size = os.path.getsize(filepath)
    if file_size == 0:
        print(f"❌ Файл пуст: {filepath}")
        return None
    
    print(f"📄 Файл найден, размер: {file_size} байт")
    
    # Импортируем FBX с максимальными настройками для материалов
    print(f"📥 Начинаем импорт FBX: {filepath}")
    
    try:
        # Используем минимальный набор параметров, которые точно поддерживаются
        # Сначала пробуем с image_search (поддерживается в Blender 2.80+)
        import_success = False
        
        # Пробуем разные варианты вызова в зависимости от версии Blender
        import_methods = [
            # Метод 1: с image_search (предпочтительно)
            lambda: bpy.ops.import_scene.fbx(filepath=filepath, image_search=True),
            # Метод 2: только filepath
            lambda: bpy.ops.import_scene.fbx(filepath=filepath),
            # Метод 3: с filter_glob
            lambda: bpy.ops.import_scene.fbx(filepath=filepath, filter_glob="*.fbx"),
        ]
        
        last_error = None
        for i, method in enumerate(import_methods):
            try:
                result = method()
                if result == {'FINISHED'}:
                    import_success = True
                    print(f"✅ Импорт успешен (метод {i+1})")
                    break
                else:
                    print(f"⚠️  Импорт вернул: {result} (метод {i+1})")
            except TypeError as e:
                # Параметр не поддерживается, пробуем следующий метод
                last_error = e
                print(f"⚠️  Метод {i+1} не поддерживается: {e}")
                continue
            except Exception as e:
                last_error = e
                print(f"⚠️  Ошибка в методе {i+1}: {e}")
                continue
        
        if not import_success:
            raise Exception(f"Все методы импорта не сработали. Последняя ошибка: {last_error}")
            
    except Exception as e:
        import traceback
        error_msg = f"❌ Ошибка при импорте FBX: {e}\n{traceback.format_exc()}"
        print(error_msg)
        return None
    
    # Находим новые объекты
    new_objects = set(bpy.context.scene.objects) - old_objects
    new_materials = set(bpy.data.materials) - old_materials
    new_images = set(bpy.data.images) - old_images
    
    print(f"✅ Импортировано объектов: {len(new_objects)}")
    print(f"✅ Импортировано материалов: {len(new_materials)}")
    print(f"✅ Импортировано изображений: {len(new_images)}")
    
    # Проверяем, что импорт создал хотя бы один объект
    if len(new_objects) == 0:
        print("⚠️  Внимание: импорт не создал новых объектов. Возможно, файл пуст или повреждён.")
        # Но не возвращаем None, так как это может быть нормально для некоторых FBX файлов
    
    # Удаляем все parent связи перед обработкой
    if new_objects:
        remove_all_parents(new_objects)
    
    # Улучшаем материалы: пытаемся восстановить текстуры
    if new_objects:
        restore_materials_from_fbx(new_objects, filepath)
    
    # Создаём коллекцию с именем файла
    fbx_name = os.path.splitext(os.path.basename(filepath))[0]
    if not fbx_name:
        fbx_name = "Imported_FBX"
    
    fbx_collection = ensure_collection(fbx_name)
    
    # Перемещаем все импортированные объекты в коллекцию
    moved_count = 0
    for obj in new_objects:
        try:
            # Убираем из всех остальных коллекций
            for src in list(obj.users_collection):
                if src != fbx_collection:
                    src.objects.unlink(obj)
            # Добавляем в коллекцию FBX
            if obj.name not in fbx_collection.objects:
                fbx_collection.objects.link(obj)
                moved_count += 1
        except Exception as e:
            print(f"⚠️  Не удалось переместить объект {obj.name} в коллекцию: {e}")
    
    print(f"✅ Создана коллекция: {fbx_name} (перемещено объектов: {moved_count})")
    return fbx_collection


def restore_materials_from_fbx(objects, fbx_path):
    """
    Пытается восстановить материалы и текстуры из FBX файла.
    Ищет текстуры в папке с FBX и подпапках, а также использует уже импортированные изображения.
    """
    fbx_dir = os.path.dirname(os.path.abspath(fbx_path))
    texture_extensions = ['.png', '.jpg', '.jpeg', '.tga', '.tiff', '.bmp', '.exr']
    
    # Сканируем папку с FBX на наличие текстур
    texture_files = {}
    if os.path.exists(fbx_dir):
        for root, dirs, files in os.walk(fbx_dir):
            for file in files:
                if any(file.lower().endswith(ext) for ext in texture_extensions):
                    base_name = os.path.splitext(file)[0].lower()
                    full_path = os.path.abspath(os.path.join(root, file))
                    texture_files[base_name] = full_path
    
    # Создаём словарь уже загруженных изображений по нормализованным путям
    loaded_images = {}
    for img in bpy.data.images:
        if img.filepath:
            # Нормализуем путь для сравнения
            try:
                norm_path = os.path.normpath(bpy.path.abspath(img.filepath))
                loaded_images[norm_path.lower()] = img
                # Также добавляем по имени файла
                img_name = os.path.basename(norm_path).lower()
                if img_name not in loaded_images:
                    loaded_images[img_name] = img
            except:
                pass
    
    # Обрабатываем материалы
    for obj in objects:
        if obj.type != 'MESH':
            continue
            
        for slot in obj.material_slots:
            if not slot.material:
                continue
                
            mat = slot.material
            # Переключаемся на использование узлов (если ещё не)
            if mat.use_nodes is False:
                mat.use_nodes = True
            
            # Ищем Principled BSDF
            bsdf = None
            if mat.node_tree:
                for node in mat.node_tree.nodes:
                    if node.type == 'BSDF_PRINCIPLED':
                        bsdf = node
                        break
                    # Также проверяем узлы изображений - возможно текстуры уже есть
                    elif node.type == 'TEX_IMAGE' and node.image:
                        # Текстура уже подключена
                        continue
                
                # Если нет Principled BSDF, создаём его
                if bsdf is None:
                    # Очищаем старые узлы
                    mat.node_tree.nodes.clear()
                    # Создаём выход материала
                    output = mat.node_tree.nodes.new(type='ShaderNodeOutputMaterial')
                    # Создаём Principled BSDF
                    bsdf = mat.node_tree.nodes.new(type='ShaderNodeBSDFPrincipled')
                    # Подключаем
                    mat.node_tree.links.new(bsdf.outputs[0], output.inputs[0])
                
                # Проверяем, есть ли уже подключённые текстуры
                has_texture = False
                for node in mat.node_tree.nodes:
                    if node.type == 'TEX_IMAGE' and node.image:
                        has_texture = True
                        break
                
                # Если текстуры нет, пытаемся найти и подключить
                if not has_texture:
                    mat_name_lower = mat.name.lower()
                    texture_found = False
                    
                    # Сначала проверяем уже загруженные изображения
                    for img_path, img in loaded_images.items():
                        img_name_lower = os.path.basename(img_path).lower() if os.path.sep in img_path else img_path.lower()
                        # Если имя изображения похоже на имя материала
                        if (mat_name_lower in img_name_lower or 
                            img_name_lower in mat_name_lower or
                            any(part in img_name_lower for part in mat_name_lower.split('_') if len(part) > 3)):
                            try:
                                # Создаём узел изображения
                                tex_node = mat.node_tree.nodes.new(type='ShaderNodeTexImage')
                                tex_node.image = img
                                tex_node.location = (-300, 0)
                                
                                # Подключаем к Base Color
                                mat.node_tree.links.new(tex_node.outputs[0], bsdf.inputs[0])
                                
                                print(f"✅ Найдена текстура для материала {mat.name}: {os.path.basename(img_path)}")
                                texture_found = True
                                break
                            except Exception as e:
                                print(f"⚠️  Не удалось подключить текстуру {img_path}: {e}")
                    
                    # Если не нашли в загруженных, ищем в файловой системе
                    if not texture_found:
                        for tex_base, tex_path in texture_files.items():
                            # Если имя текстуры похоже на имя материала
                            if (tex_base in mat_name_lower or 
                                mat_name_lower in tex_base or
                                any(part in tex_base for part in mat_name_lower.split('_') if len(part) > 3)):
                                try:
                                    # Проверяем, не загружено ли уже
                                    norm_tex_path = os.path.normpath(tex_path).lower()
                                    if norm_tex_path in loaded_images:
                                        img = loaded_images[norm_tex_path]
                                    else:
                                        # Загружаем изображение
                                        img = bpy.data.images.load(tex_path)
                                        loaded_images[norm_tex_path] = img
                                    
                                    # Создаём узел изображения
                                    tex_node = mat.node_tree.nodes.new(type='ShaderNodeTexImage')
                                    tex_node.image = img
                                    tex_node.location = (-300, 0)
                                    
                                    # Подключаем к Base Color
                                    mat.node_tree.links.new(tex_node.outputs[0], bsdf.inputs[0])
                                    
                                    print(f"✅ Найдена и загружена текстура для материала {mat.name}: {os.path.basename(tex_path)}")
                                    break
                                except Exception as e:
                                    print(f"⚠️  Не удалось загрузить текстуру {tex_path}: {e}")


# ==============================================================
# 8️⃣  Свойства сцены для хранения пути к файлу
# ==============================================================

class FBXImportProperties(bpy.types.PropertyGroup):
    """Свойства для хранения информации о выбранном FBX файле"""
    filepath: StringProperty(
        name="Путь к FBX",
        description="Путь к выбранному FBX файлу",
        default="",
        maxlen=1024,
        subtype='FILE_PATH'
    )


# ==============================================================
# 9️⃣  Операторы Blender для UI
# ==============================================================

class SELECT_OT_FBX(ImportHelper, bpy.types.Operator):
    """Оператор выбора FBX файла (без импорта)"""
    bl_idname = "file.select_fbx"
    bl_label = "Выбрать FBX файл"
    bl_description = "Выбирает FBX файл для импорта (без автоматического импорта)"
    bl_options = {'REGISTER', 'UNDO'}
    
    filename_ext = ".fbx"
    filter_glob: StringProperty(default="*.fbx", options={'HIDDEN'})
    
    def execute(self, context):
        filepath = self.filepath
        
        # Нормализуем путь
        if not os.path.isabs(filepath):
            filepath = os.path.abspath(filepath)
        
        if not os.path.exists(filepath):
            self.report({'ERROR'}, f"Файл не найден: {filepath}")
            return {'CANCELLED'}
        
        if not filepath.lower().endswith('.fbx'):
            self.report({'ERROR'}, "Выбранный файл не является FBX файлом")
            return {'CANCELLED'}
        
        # Сохраняем путь к файлу в свойствах сцены (только выбираем, не импортируем)
        if hasattr(context.scene, 'fbx_import_props'):
            context.scene.fbx_import_props.filepath = filepath
            self.report({'INFO'}, f"Файл выбран: {os.path.basename(filepath)}")
        
        return {'FINISHED'}


class IMPORT_OT_FBX(bpy.types.Operator):
    """Оператор импорта выбранного FBX файла"""
    bl_idname = "import_scene.fbx_enhanced"
    bl_label = "Импортировать выбранный FBX"
    bl_description = "Импортирует ранее выбранный FBX файл с улучшенной поддержкой материалов"
    bl_options = {'REGISTER', 'UNDO'}
    
    def execute(self, context):
        # Получаем путь к файлу из свойств сцены
        if not hasattr(context.scene, 'fbx_import_props') or not context.scene.fbx_import_props.filepath:
            self.report({'ERROR'}, "Сначала выберите FBX файл")
            return {'CANCELLED'}
        
        filepath = context.scene.fbx_import_props.filepath
        
        # Нормализуем путь
        if not os.path.isabs(filepath):
            filepath = os.path.abspath(filepath)
        
        if not os.path.exists(filepath):
            self.report({'ERROR'}, f"Файл не найден: {filepath}")
            return {'CANCELLED'}
        
        if not filepath.lower().endswith('.fbx'):
            self.report({'ERROR'}, "Выбранный файл не является FBX файлом")
            return {'CANCELLED'}
        
        try:
            result = import_fbx_with_materials(filepath)
            if result:
                self.report({'INFO'}, f"FBX импортирован: {os.path.basename(filepath)}")
                return {'FINISHED'}
            else:
                self.report({'ERROR'}, "Ошибка при импорте FBX. Проверьте консоль для деталей.")
                return {'CANCELLED'}
        except Exception as e:
            import traceback
            error_msg = f"Ошибка: {str(e)}\n{traceback.format_exc()}"
            print(error_msg)
            self.report({'ERROR'}, f"Ошибка при импорте: {str(e)}")
            return {'CANCELLED'}


class GROUP_OT_OBJECTS(bpy.types.Operator):
    """Оператор группировки объектов"""
    bl_idname = "object.group_by_base"
    bl_label = "Группировать объекты"
    bl_description = "Группирует объекты по базовому имени и создаёт коллекции"
    bl_options = {'REGISTER', 'UNDO'}
    
    def execute(self, context):
        objects_to_process = (
            context.selected_objects
            if context.selected_objects
            else context.scene.objects
        )
        
        # Удаляем все parent связи перед обработкой
        remove_all_parents(objects_to_process)
        
        groups = group_objects_by_base(objects_to_process)
        move_objects_to_collections(groups)
        
        groups_count = sum(1 for key in groups if len(groups[key]) > 1)
        self.report({'INFO'}, f"Создано коллекций: {groups_count}")
        
        # Выводим информацию о группах
        for key, objs in groups.items():
            if len(objs) > 1:
                base_name, materials = key
                mat_info = f" (материалы: {', '.join(materials)})" if materials else " (без материалов)"
                print(f'   • {base_name}{mat_info} → {len(objs)} объектов')
        
        return {'FINISHED'}


class JOIN_OT_MESHES(bpy.types.Operator):
    """Оператор объединения мешей"""
    bl_idname = "object.join_meshes_in_collections"
    bl_label = "Объединить меши"
    bl_description = "Объединяет меши внутри созданных коллекций"
    bl_options = {'REGISTER', 'UNDO'}
    
    def execute(self, context):
        objects_to_process = (
            context.selected_objects
            if context.selected_objects
            else context.scene.objects
        )
        
        # Удаляем все parent связи перед обработкой
        remove_all_parents(objects_to_process)
        
        groups = group_objects_by_base(objects_to_process)
        join_all_created_collections(groups)
        
        self.report({'INFO'}, "Объединение завершено")
        return {'FINISHED'}


class GROUP_AND_JOIN_OT_ALL(bpy.types.Operator):
    """Оператор группировки и объединения"""
    bl_idname = "object.group_and_join_all"
    bl_label = "Группировать и объединить"
    bl_description = "Выполняет группировку и объединение объектов"
    bl_options = {'REGISTER', 'UNDO'}
    
    def execute(self, context):
        objects_to_process = (
            context.selected_objects
            if context.selected_objects
            else context.scene.objects
        )
        
        # Удаляем все parent связи перед обработкой
        remove_all_parents(objects_to_process)
        
        # Группировка
        groups = group_objects_by_base(objects_to_process)
        move_objects_to_collections(groups)
        
        groups_count = sum(1 for key in groups if len(groups[key]) > 1)
        print(f'\n🗂  Создано коллекций: {groups_count}')
        
        # Объединение
        join_all_created_collections(groups)
        
        self.report({'INFO'}, f"Создано коллекций: {groups_count}, объединение завершено")
        return {'FINISHED'}


# ==============================================================
# 9️⃣  UI Панель
# ==============================================================

class OBJECT_PT_FBX_IMPORT_PANEL(bpy.types.Panel):
    """Панель для импорта FBX и работы с объектами"""
    bl_label = "FBX Импорт и Группировка"
    bl_idname = "OBJECT_PT_fbx_import_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "FBX Tools"
    
    @classmethod
    def poll(cls, context):
        """Панель всегда видима"""
        return True
    
    def draw(self, context):
        layout = self.layout
        
        # Секция импорта FBX
        box = layout.box()
        box.label(text="Импорт FBX", icon='IMPORT')
        
        # Кнопка выбора файла
        box.operator("file.select_fbx", icon='FILEBROWSER', text="Выбрать FBX файл")
        
        # Показываем выбранный файл
        box.separator()
        if hasattr(context.scene, 'fbx_import_props') and context.scene.fbx_import_props.filepath:
            filepath = context.scene.fbx_import_props.filepath
            filename = os.path.basename(filepath)
            box.label(text=f"Файл: {filename}", icon='FILE')
            # Показываем путь (сокращённый, если слишком длинный)
            if len(filepath) > 60:
                short_path = "..." + filepath[-57:]
                box.label(text=short_path, icon='FILE_FOLDER')
            else:
                box.label(text=filepath, icon='FILE_FOLDER')
            
            # Кнопка импорта (только если файл выбран)
            box.separator()
            box.operator("import_scene.fbx_enhanced", icon='IMPORT', text="Импортировать выбранный FBX")
        else:
            box.label(text="Файл не выбран", icon='INFO')
            box.label(text="Выберите файл для импорта", icon='INFO')
        
        box.separator()
        box.label(text="Поддержка материалов и текстур", icon='INFO')
        
        layout.separator()
        
        # Секция группировки
        box = layout.box()
        box.label(text="Группировка объектов", icon='GROUP')
        box.operator("object.group_by_base", icon='OUTLINER_OB_GROUP_INSTANCE', text="Группировать")
        
        layout.separator()
        
        # Секция объединения
        box = layout.box()
        box.label(text="Объединение мешей", icon='MODIFIER_ON')
        box.operator("object.join_meshes_in_collections", icon='SELECT_EXTEND', text="Объединить")
        
        layout.separator()
        
        # Комбинированная операция
        box = layout.box()
        box.label(text="Полная обработка", icon='PLAY')
        box.operator("object.group_and_join_all", icon='CHECKMARK', text="Группировать и объединить")


# ==============================================================
# 🔟  Регистрация классов
# ==============================================================

classes = [
    FBXImportProperties,
    SELECT_OT_FBX,
    IMPORT_OT_FBX,
    GROUP_OT_OBJECTS,
    JOIN_OT_MESHES,
    GROUP_AND_JOIN_OT_ALL,
    OBJECT_PT_FBX_IMPORT_PANEL,
]


def register():
    """Регистрирует все классы операторов и панелей"""
    for cls in classes:
        try:
            bpy.utils.register_class(cls)
        except ValueError:
            # Класс уже зарегистрирован, пропускаем
            pass
    
    # Регистрируем свойство сцены для хранения пути к файлу
    if not hasattr(bpy.types.Scene, 'fbx_import_props'):
        bpy.types.Scene.fbx_import_props = bpy.props.PointerProperty(type=FBXImportProperties)


def unregister():
    """Отменяет регистрацию всех классов"""
    # Удаляем свойство сцены
    if hasattr(bpy.types.Scene, 'fbx_import_props'):
        del bpy.types.Scene.fbx_import_props
    
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            # Класс не был зарегистрирован, пропускаем
            pass


# ==============================================================
# 1️⃣1️⃣  Основное тело скрипта (для прямого запуска)
# ==============================================================

if __name__ == '__main__':
    # Регистрируем операторы и панель
    register()
    
    # Если скрипт запущен напрямую, открываем панель
    # (в Blender панель будет доступна в боковой панели N)
    print("\n=== FBX Импорт и Группировка ===")
    print("Панель доступна в боковой панели (N) → вкладка 'FBX Tools'")
    print("Или используйте операторы через F3 (Search)\n")
