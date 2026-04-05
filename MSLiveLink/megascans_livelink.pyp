import c4d
from c4d import gui
import json, sys, socket, time, os, random, time
from c4d import storage
from c4d.threading import C4DThread
from ctypes import pythonapi, c_void_p, py_object

# 全局服务器引用
thread_ = None
host, port = '127.0.0.1', 24420 # 端口号，任意大于20000的数字
# 当前插件版本
pluginVersion = "1.5"
# 插件ID，从Maxon PluginCafe论坛获取
pluginID = 1051284
pluginIDCommandData = 1051282
BC_WORLD_ID = 1051281
BC_IMPORT_MS_ASSET = 1051285
BC_ADD_OBJ = 1051283
BC_DO_SOMETHING_ELSE = 1000001

# 获取当前C4D版本
C4D_version = c4d.GetC4DVersion()
# 当前渲染引擎
Renderer = 0

printDebugInfo = True # 在控制台打印调试信息
printExceptions = True # 在控制台打印异常信息

supportedRenderEngines = [0, 1023342, 1036219, 1029988]

# 后台服务器线程，用于监听Bridge发送的数据
class BGThread(C4DThread):
    end = False

    # 检查线程是否需要退出
    def TestDBreak(self):
        return bool(self.end) 

    def GetFreeBcId(self, bc):
        # 如果bc为空，使用第一个条目
        if not len(bc):
            return 0
        
        # 获取所有已使用的索引
        usedIds = [x for x, y in bc if y is not None]
        
        # 如果最小已用索引大于0，说明0空闲
        if min(usedIds) > 0:
            return 0
        
        # 遍历查找空闲ID
        for i in range(0, max(usedIds)):
            if i not in usedIds:
                return i
            
        # 如果没有空隙，返回列表长度
        return len(usedIds)
    
    # 启动线程监听端口
    def Main(self):

        try:
            self.socket_ = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket_.bind((host, port))

            while True:
                # 检查线程是否需要关闭
                if self.TestBreak():
                    return

                time.sleep(0.01)

                self.socket_.listen(5)
                client, addr = self.socket_.accept()
                data = ""
                buffer_size = 4096*2
                data = client.recv(buffer_size)

                # 检查线程是否需要关闭
                if self.TestBreak():
                    return
                elif data == "Bye Megascans":
                    self.end = True
                    self.End()
                    return

                if data != "":
                    self.TotalData = b""
                    self.TotalData += data
                    while True:
                        # 检查线程是否需要关闭
                        if self.TestBreak():
                            return
                        data = client.recv(4096*2)
                        
                        # 检查线程是否需要关闭
                        if self.TestBreak():
                            return
                        elif data == "Bye Megascans":
                            self.end = True
                            self.End()
                            return

                        if data : self.TotalData += data
                        else:
                            if(self.TotalData != None):
                                
                                # 获取全局容器
                                bcWorld = c4d.GetWorldContainerInstance()

                                # 获取存储消息的BaseContainer
                                bcPlugin = bcWorld.GetContainerInstance(BC_WORLD_ID)
                                if not bcPlugin:
                                    bcPlugin = c4d.BaseContainer()
                                    bcWorld[BC_WORLD_ID] = bcPlugin
                                    bcPlugin = bcWorld.GetContainerInstance(BC_WORLD_ID)

                                # 将数据序列化到BaseContainer
                                bcEvent = c4d.BaseContainer(BC_IMPORT_MS_ASSET)
                                bcEvent[0] = self.TotalData.decode('utf-8')

                                # 获取空闲索引
                                index = 0
                                bcPlugin[index] = bcEvent

                                # 发送消息触发MessageData
                                c4d.SpecialEventAdd(pluginID, int(index), 0)

                                self.TotalData = None
                            break
        except Exception as e:
            if(printExceptions):
                print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)

# Megascans资产导入器
class MS_Importer ():

    def __init__(self, imported_data, useEXRs, applyMatToSelection, useDisplacement_):
        
        if(C4D_version < 19000):
            show_error_message("Your current version of C4D is not supported. Supported versions of Cinema4D are: R19 and R20")
            return;

        # 当前渲染引擎
        self.renderEngine = getRenderEngine();
        if(self.renderEngine != 0 and  self.renderEngine != 1036219 and  self.renderEngine != 1029988 and  self.renderEngine != 1029525): 
            show_error_message("Your current render engine is not supported. Supported render engines are: Physical, Standard, Octane, Redshift, and Arnold")
            return;

        try:
            self.current_geo_import = []
            self.useDisplacement = useDisplacement_
            json_array = json.loads(imported_data)

            for js in json_array:

                self.json_data = js

                self.selectedObjects = []

                self.assetType = self.json_data["type"]  # 资产类型
                self.assetPath = self.json_data["path"]  # 资产路径
                self.assetID = self.json_data["id"]  # 资产ID
                self.previewSize = 11
                self.isMetal = bool(self.json_data["category"] == "Metal")  # 是否为金属材质
                self.hasVariations = False;

                self.applyToSelection = applyMatToSelection and bool(self.assetType == "surface")
                self.isOpaque = True
                self.useBillboard = False

                # 根据分辨率设置预览大小
                if self.json_data["resolution"] == "4K":
                    self.previewSize = 12
                elif self.json_data["resolution"] == "8K":
                    self.previewSize = 13

                # 基础贴图类型列表
                baseTextures = ["albedo", "displacement", "normal", "roughness",
                                "specular", "normalbump", "ao", "opacity",
                                "translucency", "gloss", "metalness", "bump", "fuzz"]

                if(self.assetType == "3dplant"):
                    # 判断是否需要使用billboard材质
                    activeLOD = self.json_data["activeLOD"]
                    activeLODNum = activeLOD[3]
                    lastLOD = self.json_data["lodList"][len(self.json_data["lodList"]) - 1]["lod"]
                    lastLODNum = lastLOD[3]

                    if(activeLODNum >= lastLODNum):
                        self.useBillboard = True

                # 创建贴图列表，元组格式：(贴图格式, 贴图类型, 贴图路径)
                self.textureList = []
                for obj in self.json_data["components"]:
                    if obj["type"] in baseTextures:
                        if(obj["type"] == "displacement"):
                            if useEXRs and useDisplacement_ and (obj["format"] != "exr") and getRenderEngine() != 1029525:
                                disp_path_recv = obj["path"]
                                k = disp_path_recv.rfind(obj["format"])
                                disp_path_exr = disp_path_recv[:k] + "exr"
                                if(os.path.isfile(disp_path_exr)):
                                    self.textureList.append(("exr", obj["type"], disp_path_exr))
                                else:
                                    self.textureList.append((obj["format"], obj["type"], obj["path"]))
                            elif useDisplacement_:
                                self.textureList.append((obj["format"], obj["type"], obj["path"]))
                        else:
                            self.textureList.append((obj["format"], obj["type"], obj["path"]))
                            if(obj["type"] == "opacity"):
                                self.isOpaque = False
                
                # Billboard材质处理
                if(self.assetType == "3dplant" and len(self.textureList) > 0):
                    activeLOD = self.json_data["activeLOD"]
                    activeLODNum = activeLOD[3]
                    lastLOD = self.json_data["lodList"][len(self.json_data["lodList"]) - 1]["lod"]
                    lastLODNum = lastLOD[3]

                    if(activeLODNum >= lastLODNum):
                        self.useBillboard = True
                        tempList = []
                        for obj in self.textureList:
                            tempList.append((obj[0], obj[1], obj[2].replace("Atlas", "Billboard")))
                        self.textureList = tempList

                # 几何体列表
                self.geometryList = [(obj["format"], obj["path"]) for obj in self.json_data["meshList"]]

                # 创建资产名称
                if "name" in self.json_data.keys():
                    self.assetName = self.json_data["name"].replace(" ", "_")
                else:
                    self.assetName = os.path.basename(self.json_data["path"]).replace(" ", "_")
                if len(self.assetName.split("_")) > 2:
                    self.assetName = "_".join(self.assetName.split("_")[:-1])

                self.materialName = self.assetName + '_' + self.assetID

                if self.assetType == "brush":
                    print("Brushes are not supported yet.")
                    return

                # Initialize the import method to start building our shader and import our geometry
                self.initImportProcess()
                if(printDebugInfo):
                    print("Imported asset from" + self.assetName + " Quixel Bridge")

        except Exception as e:
            show_error_message("Bridge LiveLink Error: Failed to read the asset data.")
            if(printExceptions):
                print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)

    def initImportProcess (self):
        try:
            self.imported_geo = []
            self.existing_geo = []
            doc = c4d.documents.GetActiveDocument()
            self.has_geometry = False 
            
            self.existing_geo = doc.GetObjects()
            self.has_geometry = False
            if len(self.geometryList) >= 1:
                self.has_geometry = True
                self.import_geometry()
                current_obj = doc.GetObjects()
                for i in current_obj:
                    if i not in self.existing_geo:
                        # 缩放几何体到2.54以获得准确的置换效果
                        i[c4d.ID_BASEOBJECT_REL_SCALE,c4d.VECTOR_X] = 2.54
                        i[c4d.ID_BASEOBJECT_REL_SCALE,c4d.VECTOR_Y] = 2.54
                        i[c4d.ID_BASEOBJECT_REL_SCALE,c4d.VECTOR_Z] = 2.54
                        self.imported_geo.append(i)
            
            if len(self.textureList) >= 1:
                if(printDebugInfo):
                    print("TextureList count: " + str(len(self.textureList)))
                    for t in self.textureList:
                        print("Texture: " + str(t[1]) + " -> " + str(t[2]))
                self.setup_material()

            Refresh()
        except Exception as e:
            show_error_message("Bridge LiveLink Error: Failed to process the asset data.")
            if(printExceptions):
                print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)

    # 导入几何体
    def import_geometry (self):
        try:
            if len(self.geometryList) >= 1:
                for obj in self.geometryList:
                    AddGeometry(obj[1])
        except Exception as e:
            show_error_message("Bridge LiveLink Error: Failed to import geometry.")
            if(printExceptions):
                print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)

    # 根据当前渲染引擎设置材质
    def setup_material (self):
        try:
            if(printDebugInfo):
                print("Render Engine: " + str(self.renderEngine))
            ''' 渲染引擎ID
            ("ProRender", 1037639),
            ("Arnold", 1029988),
            ("Corona", 1030480),
            ("Octane", 1029525),
            ("Physical", 0),
            ("Redshift", 1036219),
            ("V-Ray", 1019782)]
            '''
            mat = None
            if(self.renderEngine == 0): # Physical/Standard
                mat = physical_material(self.textureList, self.materialName, self.has_geometry, self.previewSize, self.isMetal)
                if mat != None:
                    ApplyMaterialToGeometry(mat, self.imported_geo, self.applyToSelection, self.isOpaque, self.useDisplacement, self.current_geo_import)
            elif(self.renderEngine == 1036219): # Redshift
                mat = redshift_material(self.textureList, self.materialName, self.isMetal)
                if mat != None:
                    ApplyMaterialToGeometry(mat, self.imported_geo, self.applyToSelection, self.isOpaque, self.useDisplacement, self.current_geo_import)
            elif(self.renderEngine == 1029988): # Arnold
                mat = arnold_material(self.textureList, self.materialName, self.has_geometry, self.isMetal)
                if mat != None:
                    ApplyMaterialToGeometry(mat, self.imported_geo, self.applyToSelection, self.isOpaque, self.useDisplacement, self.current_geo_import)
            elif(self.renderEngine == 1029525): # Octane
                mat = octane_material(self.textureList, self.materialName, self.has_geometry, self.previewSize, self.isMetal)
                if mat != None:
                    ApplyMaterialToGeometry(mat, self.imported_geo, self.applyToSelection, self.isOpaque, self.useDisplacement, self.current_geo_import)
        except Exception as e:
            show_error_message("Bridge LiveLink Error: Failed to setup material.")
            if(printExceptions):
                print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)

#####################################################################################
#############################------------------######################################
#----------------------------  材质设置  -------------------------------------#
#############################------------------######################################
#####################################################################################

############# Physical/Standard渲染器材质设置 #########################
def physical_material (texture_list, matName, has_geometry, previewSize, isMetal):

    maps_ = [item[1] for item in texture_list]

    try:
        mat = c4d.Material()
    except Exception as e:
        show_error_message("Bridge LiveLink Error: Failed to create the material.")
        if(printExceptions):
            print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)
        return None

    # 设置材质名称
    mat.SetName(matName)

    mat.RemoveReflectionLayerIndex(0) # 移除默认高光层
    mat.AddReflectionLayer() # 添加lambertian漫反射层
    mat.AddReflectionLayer() # 添加GGX层
    
    # 开启颜色节点
    mat[c4d.MATERIAL_USE_COLOR] = True

    color_layer = mat.GetReflectionLayerIndex(1) # 获取颜色层引用
    refl_layer = mat.GetReflectionLayerIndex(0) # 获取金属/非金属层引用

    # 设置层名称
    color_layer.SetName("Base Color")
    refl_layer.SetName("Metal" if isMetal else "Non-Metal")
    # 设置层类型为lambertian和GGX
    mat[color_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_DISTRIBUTION] = 7 
    mat[color_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_VALUE_SPECULAR] = 0 # 设置高光强度
    mat[color_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_VALUE_BUMP_MODE] = 2 # 设置凹凸强度模式

    mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_DISTRIBUTION] = 3
    mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_VALUE_SPECULAR] = 0 # 设置高光强度
    mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_VALUE_BUMP_MODE] = 2 # 设置凹凸强度模式

    # 其他设置
    mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_VALUE_ROUGHNESS] = 1 # 100%粗糙度
    # 根据类型设置菲涅尔属性
    if isMetal:
        mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_VALUE_SPECULAR] = 1 # 100%高光强度
        mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_FRESNEL_MODE] = 2 # 导体
        mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_FRESNEL_VALUE_ETA] = 1.52 # IOR
        mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_FRESNEL_OPAQUE] = True # 不透明
    else:
        mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_FRESNEL_MODE] = 1 # 电介质
        mat[refl_layer.GetDataID() + c4d.REFLECTION_LAYER_FRESNEL_VALUE_IOR] = 1.52 # IOR
    
    try:
        
        for item in texture_list:

            # 创建albedo设置
            if item[1] == "albedo":
                Create_Bitmap(mat, item[2], "Albedo", color_layer.GetDataID() + c4d.REFLECTION_LAYER_COLOR_TEXTURE, False)
                Create_Bitmap(mat, item[2], "Albedo", c4d.MATERIAL_COLOR_SHADER, False)

            # 创建metalness设置
            elif item[1] == "metalness":
                Create_Bitmap(mat, item[2], "Metalness", refl_layer.GetDataID() + c4d.REFLECTION_LAYER_TRANS_TEXTURE, not isMetal)
            
            # 创建roughness设置
            elif item[1] == "roughness":
                Create_Bitmap(mat, item[2], "Roughness", refl_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_SHADER_ROUGHNESS, False)
            
            # 创建gloss设置
            elif item[1] == "gloss" and "roughness" not in maps_:
                Create_Bitmap(mat, item[2], "Gloss", refl_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_SHADER_ROUGHNESS, True)

            # 创建normal设置
            elif item[1] == "normal":
                Create_Bitmap(mat, item[2], "Normals", color_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_SHADER_BUMP_CUSTOM, False)
                Create_Bitmap(mat, item[2], "Normals", refl_layer.GetDataID() + c4d.REFLECTION_LAYER_MAIN_SHADER_BUMP_CUSTOM, False)
                # sha = c4d.BaseList2D(c4d.Xbitmap)
                # sha[c4d.BITMAPSHADER_FILENAME] = item[2]
                # mat.InsertShader( sha )
                # mat[c4d.MATERIAL_NORMAL_SHADER] = sha
                # mat[c4d.MATERIAL_USE_NORMAL] = True

            # Create the displacement setup.
            elif item[1] == "displacement":
                sha = c4d.BaseList2D(c4d.Xbitmap)
                sha[c4d.BITMAPSHADER_FILENAME] = item[2]
                mat.InsertShader( sha )
                mat[c4d.MATERIAL_DISPLACEMENT_SHADER] = sha
                mat[c4d.MATERIAL_USE_DISPLACEMENT] = True
                mat[c4d.MATERIAL_DISPLACEMENT_HEIGHT] = 1 if has_geometry else 10
                mat[c4d.MATERIAL_DISPLACEMENT_SUBPOLY] = True

            # Create the opacity/alpha setup.
            elif item[1] == "opacity":
                sha = c4d.BaseList2D(c4d.Xbitmap)
                sha[c4d.BITMAPSHADER_FILENAME] = item[2]
                mat.InsertShader( sha )
                mat[c4d.MATERIAL_ALPHA_SHADER] = sha
                mat[c4d.MATERIAL_USE_ALPHA] = True

    except Exception as e:
        show_error_message("Bridge LiveLink Error: Failed to import the textures.")
        if(printExceptions):
            print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)
        return None

    #Set the preview size
    mat[c4d.MATERIAL_PREVIEWSIZE] = previewSize
    #update the material
    mat.Message(c4d.MSG_UPDATE)
    mat.Update(True, True)

    #Insert the material in the document
    doc = c4d.documents.GetActiveDocument()
    doc.InsertMaterial(mat)

    return mat

############# Redshift渲染器材质设置 #########################
def redshift_material (texture_list, matName, isMetal):

    maps_ = [item[1] for item in texture_list]

    # 导入redshift库
    try:
        import redshift
    except Exception as e:
        if(printExceptions):
            print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)
        return None
    
    doc = c4d.documents.GetActiveDocument()
    # 创建材质
    c4d.CallCommand(1036759, 1000)
    mat = doc.GetFirstMaterial()
    mat.SetName(matName)
    NodeMaster = redshift.GetRSMaterialNodeMaster(mat)
    root = NodeMaster.GetRoot()

    output = root.GetDown()
    RShader = output.GetNext()
    # 设置BRDF为GGX
    RShader[c4d.REDSHIFT_SHADER_MATERIAL_REFL_BRDF] = 1
    RShader[c4d.REDSHIFT_SHADER_MATERIAL_REFL_FRESNEL_MODE] = 2
    RShader[c4d.REDSHIFT_SHADER_MATERIAL_REFL_METALNESS] = 1 if isMetal else 0
    # Add some outputs to the redshift node
    RShader.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(c4d.REDSHIFT_SHADER_MATERIAL_DIFFUSE_COLOR)), message=True)
    RShader.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(c4d.REDSHIFT_SHADER_MATERIAL_REFL_ROUGHNESS)), message=True)
    
    

    normal_index = 2
    sss_index = 3
    if "metalness" in maps_:
        RShader.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(c4d.REDSHIFT_SHADER_MATERIAL_REFL_METALNESS)), message=True)
        normal_index = 3
        sss_index = 4
    
    RShader.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(10062)), message=True)

    if "translucency" in maps_:
        RShader.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(c4d.REDSHIFT_SHADER_MATERIAL_TRANSL_COLOR)), message=True)

    try:
        for item in texture_list:
            # Create the albedo and ao setup.
            if item[1] == "albedo":
                COL_NODE = CreateRedshiftNode(NodeMaster, root, item[2], "Albedo", 0, RShader, False, -100, 200)
                if ".exr" not in item[2]:
                    COL_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_GAMMAOVERRIDE] = True
                    COL_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_SRGB] = True
                COL_NODE.GetOutPort(0).Connect(RShader.GetInPort(0))
                if "ao" in maps_:
                    for tex in texture_list:
                        if tex[1] == "ao":
                            COL_NODE.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(c4d.REDSHIFT_SHADER_TEXTURESAMPLER_COLOR_MULTIPLIER)), message=True)
                            AO_NODE = CreateRedshiftNode(NodeMaster, root, tex[2], "AO", 0, COL_NODE, False, -250, 200)
                            AO_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_GAMMAOVERRIDE] = True

            # Create the gloss setup.
            elif item[1] == "gloss" and "roughness" not in maps_:
                GLOSS_NODE, INV_GLOSS_NODE = CreateRedshiftNode(NodeMaster, root, item[2], "Gloss", 1, RShader, True, -100, 250)
                INV_GLOSS_NODE.GetOutPort(0).Connect(RShader.GetInPort(1))
                GLOSS_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_GAMMAOVERRIDE] = True
                GLOSS_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_SRGB] = False
            # Create the roughness setup.
            elif item[1] == "roughness":
                REFL_NODE = CreateRedshiftNode(NodeMaster, root, item[2], "Roughness", 1, RShader, False, -100, 250)
                REFL_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_GAMMAOVERRIDE] = True
                REFL_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_SRGB] = False
            # Create the metalness setup.
            elif item[1] == "metalness":
                TRANSMISSION_NODE = CreateRedshiftNode(NodeMaster, root, item[2], "Metalness", 2, RShader, False, -100, 300)
                TRANSMISSION_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_GAMMAOVERRIDE] = True
                TRANSMISSION_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_SRGB] = False
            # Create the normal setup.
            elif item[1] == "normal":
                BUMP_Node = NodeMaster.CreateNode(root, 1036227, None, -100, 350)
                BUMP_Node[c4d.GV_REDSHIFT_SHADER_META_CLASSNAME] = "BumpMap"
                # BUMP_Node[c4d.REDSHIFT_SHADER_BUMPMAP_UNBIASEDNORMALMAP] = True
                BUMP_Node.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(10000)), message=True)
                BUMP_Node[c4d.REDSHIFT_SHADER_BUMPMAP_INPUTTYPE] = 1
                NRM_NODE = CreateRedshiftNode(NodeMaster, root, item[2], "Normals", 0, BUMP_Node, False, -250, 350)
                NRM_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_GAMMAOVERRIDE] = True
                NRM_NODE[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_SRGB] = False
                BUMP_Node.GetOutPort(0).Connect(RShader.GetInPort(normal_index))
            # Create the opacity setup.
            elif item[1] == "opacity":
                SPRITE_Node = NodeMaster.CreateNode(root, 1036227, None, 200, 200)
                SPRITE_Node[c4d.GV_REDSHIFT_SHADER_META_CLASSNAME] = "Sprite"
                SPRITE_Node[c4d.REDSHIFT_SHADER_SPRITE_TEX0, c4d.REDSHIFT_FILE_PATH] = item[2]
                SPRITE_Node.GetOutPort(0).Connect(output.GetInPort(0))
                SPRITE_Node.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(10000)), message=True)
                RShader.GetOutPort(0).Connect(SPRITE_Node.GetInPort(0))
                # Old opacity setup
                #Alpha_Node = CreateRedshiftNode(NodeMaster, root, item[2], "Opacity_", "Opacity", 4, RShader, False, -100, 400)
                #Alpha_Node[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_GAMMAOVERRIDE] = True
            # Create the translucency setup.
            elif item[1] == "translucency":
                RShader[c4d.REDSHIFT_SHADER_MATERIAL_TRANSL_WEIGHT] = 1
                Translucency_NODE = CreateRedshiftNode(NodeMaster, root, item[2], "Translucency", sss_index, RShader, False, -100, 450)
            # Create the normal setup.
            elif item[1] == "displacement":
                output.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(10001)), message=True)
                DISP_Node = NodeMaster.CreateNode(root, 1036227, None, 100, 500)
                DISP_Node[c4d.GV_REDSHIFT_SHADER_META_CLASSNAME] = "Displacement"
                DISP_Node.AddPort(c4d.GV_PORT_INPUT, c4d.DescID(c4d.DescLevel(10000)), message=True)
                DISP_Node[c4d.REDSHIFT_SHADER_DISPLACEMENT_SPACE_TYPE] = 2
                DISPNODETEX = CreateRedshiftNode(NodeMaster, root, item[2], "Displacement", 0, DISP_Node, False, -100, 550)
                DISPNODETEX[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0_GAMMAOVERRIDE] = True
                DISP_Node.GetOutPort(0).Connect(output.GetInPort(1))

        
        # Update the material
        mat.Update(True, True)
        return mat

    except Exception as e:
        show_error_message("Bridge LiveLink Error: Failed to import the textures.")
        if(printExceptions):
            print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)
        return None

# Create a redshift texture node
def CreateRedshiftNode(NodeMaster, root, texPath, NAME, LINK, RShader, INV, posX, posY):
    Node = NodeMaster.CreateNode(root, 1036227, None, posX, posY)
    #if NAME == "Normals":
    #    META_CLASSNAME = "NormalMap"
    #else:
    #    META_CLASSNAME = "TextureSampler"
    META_CLASSNAME = "TextureSampler"
    Node[c4d.GV_REDSHIFT_SHADER_META_CLASSNAME] = META_CLASSNAME
    Node[c4d.ID_BASELIST_NAME] = NAME
    Node[c4d.REDSHIFT_SHADER_TEXTURESAMPLER_TEX0, c4d.REDSHIFT_FILE_PATH] = texPath
    if INV:
        INV_Node = NodeMaster.CreateNode(root, 1036227, None, posX+160, posY)
        INV_Node[c4d.GV_REDSHIFT_SHADER_META_CLASSNAME] = "RSMathInvColor"
        Node.GetOutPort(0).Connect(INV_Node.GetInPort(0))
        INV_Node.GetOutPort(0).Connect(RShader.GetInPort(LINK))
        return (Node, INV_Node)
    elif RShader != None:
        Node.GetOutPort(0).Connect(RShader.GetInPort(LINK))
        return Node

############# Arnold渲染器材质设置 #########################
def CreateArnoldShader(mat, ID, x, y):
    msg = c4d.BaseContainer()
    msg.SetInt32(1000, 1029)
    msg.SetInt32(2001, 1033990)
    msg.SetInt32(2002, ID)
    msg.SetInt32(2003, x)
    msg.SetInt32(2004, y)
    mat.Message(c4d.MSG_BASECONTAINER, msg)
    return msg.GetLink(2011)

def SetBaseShader(mat, shader, rootPortId):
    msg = c4d.BaseContainer()
    msg.SetInt32(1000, 1033)
    msg.SetLink(2001, shader)
    msg.SetInt32(2002, 0)
    msg.SetInt32(2003, rootPortId)
    mat.Message(c4d.MSG_BASECONTAINER, msg)
    return msg.GetBool(2011)

def AddConnection(mat, srcNode, dstNode, dstPortId):
    msg = c4d.BaseContainer()
    msg.SetInt32(1000, 1031)
    msg.SetLink(2001, srcNode)
    msg.SetInt32(2002, 0)
    msg.SetLink(2003, dstNode)
    msg.SetInt32(2004, dstPortId)
    mat.Message(c4d.MSG_BASECONTAINER, msg)
    return msg.GetBool(2011)

def arnold_material (texture_list, matName, has_geometry, isMetal):

    maps_ = [item[1] for item in texture_list]

    doc = c4d.documents.GetActiveDocument()
    # Create the material
    try:
        mat = c4d.BaseMaterial(1033991)
    except:
        show_error_message("Bridge LiveLink Error: Failed to create the material.")
        return False
    if mat is None:
        return False
    
    mat.SetName(matName)
    # Insert the material into the current document
    doc.InsertMaterial(mat)

    # Create root shader
    standard = CreateArnoldShader(mat, 314733630, 500, 100)
    SetBaseShader(mat, standard, 537905099)
    standard.SetName(matName)
    standard.GetOpContainerInstance().SetFloat(1182964519, 1) # Base: Weight
    standard.GetOpContainerInstance().SetFloat(1876347704, 0) # Specular Roughness Value
    standard.GetOpContainerInstance().SetFloat(1046994997, 0) # Specular Weight Value
    standard.GetOpContainerInstance().SetFloat(220096084, 1.52) # Specular IOR
    standard.GetOpContainerInstance().SetFloat(1875191464, 1 if isMetal else 0) # Metalness value

    try:
        for item in texture_list:

            # Create the albedo setup.
            if item[1] == "albedo":
                Albedo_Node = CreateArnoldShader(mat, 262700200, 0, 50)
                Albedo_Node.SetName("Albedo")
                Albedo_Node.GetOpContainerInstance().SetFilename(1737748425, item[2])
                Albedo_Node.GetOpContainerInstance().SetString(868305056, "sRGB") # Set Color space
                AddConnection(mat, Albedo_Node, standard, 1044225467)
                if "ao" in maps_:
                    for tex in texture_list:
                        if tex[1] == "ao":
                            # Create the ao setup.
                            AO_Node = CreateArnoldShader(mat, 262700200, -250, 50)
                            AO_Node.SetName("AO")
                            AO_Node.GetOpContainerInstance().SetFilename(1737748425, tex[2])
                            AO_Node.GetOpContainerInstance().SetString(868305056, "linear") # Set Color space
                            AddConnection(mat, AO_Node, Albedo_Node, 1426019114) #Multiply with Albedo
            # Create the metalness setup.
            elif item[1] == "metalness" :
                Specular_Node = CreateArnoldShader(mat, 262700200, 0, 150)
                Specular_Node.SetName("Metalness")
                Specular_Node.GetOpContainerInstance().SetFilename(1737748425, item[2])
                Specular_Node.GetOpContainerInstance().SetString(868305056, "linear") # Set Color space
                AddConnection(mat, Specular_Node, standard, 1875191464)
            #Create the normal setup
            elif item[1] == "normal":
                NRM_Node = CreateArnoldShader(mat, 262700200, 0, 200)
                NRM_Node.SetName("Normals")
                NRM_Node.GetOpContainerInstance().SetFilename(1737748425, item[2])
                NRM_Node.GetOpContainerInstance().SetString(868305056, "linear") # Set Color space
                NRM_Map_Node = CreateArnoldShader(mat, 1512478027, 250, 200)
                AddConnection(mat, NRM_Node, NRM_Map_Node, 2075543287)
                AddConnection(mat, NRM_Map_Node, standard, 244376085)
            #Create the gloss setup
            elif item[1] == "gloss" and "roughness" not in maps_:
                Gloss_Node = CreateArnoldShader(mat, 262700200, 0, 100)
                Gloss_Node.SetName("Gloss")
                Gloss_Node.GetOpContainerInstance().SetFilename(1737748425, item[2])
                Gloss_Node.GetOpContainerInstance().SetString(868305056, "linear") # Set Color space
                Gloss_CC_Node = CreateArnoldShader(mat, 1211336267, 250, 100)
                Gloss_CC_Node.SetName("Invert Gloss")
                Gloss_CC_Node.GetOpContainerInstance().SetBool(1952672187, True)
                Gloss_CC_Node.GetOpContainerInstance().SetFloat(1582985598, 0) # Exposure
                AddConnection(mat, Gloss_Node, Gloss_CC_Node, 2023242509)
                AddConnection(mat, Gloss_CC_Node, standard, 2099493681)
            elif item[1] == "roughness":
                Roughness_Node = CreateArnoldShader(mat, 262700200, 0, 100)
                Roughness_Node.SetName("Roughness")
                Roughness_Node.GetOpContainerInstance().SetFilename(1737748425, item[2])
                Roughness_Node.GetOpContainerInstance().SetString(868305056, "linear") # Set Color space
                AddConnection(mat, Roughness_Node, standard, 2099493681)
            #Create the displacement setup
            elif item[1] == "displacement":
                DISP_Node = CreateArnoldShader(mat, 262700200, 400, 350)
                DISP_Node.SetName("Displacement")
                DISP_Node.GetOpContainerInstance().SetFilename(1737748425, item[2])
                DISP_Node.GetOpContainerInstance().SetString(868305056, "linear") # Set Color space
                NRM_DISP_Node = CreateArnoldShader(mat, 1270483482, 630, 300)
                NRM_DISP_Node.GetOpContainerInstance().SetInt32(748850620, 1) # Displacement scale.
                NRM_DISP_Node.GetOpContainerInstance().SetFloat(1762879056, 0.5) # Displacement scalar zero value.
                AddConnection(mat, DISP_Node, NRM_DISP_Node, 276937581)
                SetBaseShader(mat, NRM_DISP_Node, 537905100)
            # Create the opacity setup.
            elif item[1] == "opacity":
                Opacity_Node = CreateArnoldShader(mat, 262700200, 0, 250)
                Opacity_Node.SetName("Opacity")
                Opacity_Node.GetOpContainerInstance().SetFilename(1737748425, item[2])
                Opacity_Node.GetOpContainerInstance().SetString(868305056, "linear") # Set Color space
                AddConnection(mat, Opacity_Node, standard, 784568645)
            # Create the translucency setup.
            elif item[1] == "translucency":
                standard.GetOpContainerInstance().SetFloat(639969601, 0.1)
                standard.GetOpContainerInstance().SetFloat(657869786, 0.4)
                standard.GetOpContainerInstance().SetFloat(110275456, 1)
                standard.GetOpContainerInstance().SetVector(276268506, c4d.Vector(1,1,1))
                Translucency_NODE = CreateArnoldShader(mat, 262700200, 0, 300)
                Translucency_NODE.SetName("Translucency (SSS)")
                Translucency_NODE.GetOpContainerInstance().SetFilename(1737748425, item[2])
                Translucency_NODE.GetOpContainerInstance().SetString(868305056, "sRGB") # Set Color space
                AddConnection(mat, Translucency_NODE, standard, 676401187)
                
  
    except Exception as e:
        if(printExceptions):
            print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)
        return None

    # Update the material and add it to the current document
    mat.Update(True, True)
    return mat

############# Octane渲染器材质设置 #########################
def octane_material (texture_list, matName, has_geometry, previewSize, isMetal):
    
    maps_ = [item[1] for item in texture_list]
    transform_node = None

    doc = c4d.documents.GetActiveDocument()
    # 创建材质
    try:
        mat = c4d.BaseMaterial(1029501)
    except:
        show_error_message("Bridge LiveLink Error: Failed to create the material.")
        return None
    
    mat[c4d.OCT_MATERIAL_TYPE] = 2516
    mat.SetName(matName)

    # 设置BRDF模型为GGX
    try:
        mat[c4d.OCT_MAT_BRDF_MODEL] = 2
    except:
        pass

    try:
        # 禁用所有着色器（默认启用）
        mat[c4d.OCT_MAT_USE_COLOR] = False
        mat[c4d.OCT_MAT_USE_SPECULAR] = False
        mat[c4d.OCT_MAT_USE_ROUGHNESS] = False
        mat[c4d.OCT_MAT_USE_ANISO] = False
        mat[c4d.OCT_MAT_USE_SHEEN] = False
        mat[c4d.OCT_MAT_USE_COATING] = False
        mat[c4d.OCT_MAT_USE_FILMWIDTH] = False
        mat[c4d.OCT_MAT_USE_BUMP] = False
        mat[c4d.OCT_MAT_USE_NORMAL] = False
        mat[c4d.OCT_MAT_USE_DISPLACEMENT] = False
        mat[c4d.OCT_MAT_USE_OPACITY] = False
        mat[c4d.OCT_MAT_USE_DISPERSION] = False
        mat[c4d.OCT_MAT_USE_TRANSMISSION] = False
        mat[c4d.OCT_MAT_USE_EMISSION] = False
        mat[c4d.OCT_MAT_USE_MEDIUM] = False
        mat[c4d.OCT_MAT_USE_FAKESHADOW] = False
        mat[c4d.OCT_MATERIAL_INDEX_N] = 1.52 #IOR Octane
        mat[c4d.OCT_MATERIAL_INDEX] = 1.52 #IOR Octane
        mat[c4d.OCT_MAT_SPECULAR_MAP_FLOAT] = 1 if isMetal else 0

        #Create transform node
        transform_node = c4d.BaseList2D(1030961)
        mat.InsertShader(transform_node)

    except:
        pass

    try:
        for item in texture_list:

            # 创建albedo设置
            if item[1] == "albedo":
                mat[c4d.OCT_MAT_USE_COLOR] = True
                Albedo_Shader = OCTANE_CreateShader(mat, item[2], "Albedo", c4d.OCT_MATERIAL_DIFFUSE_LINK, False)
                if transform_node and Albedo_Shader:
                    Albedo_Shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node
            # 创建metalness设置
            elif item[1] == "metalness":
                Metalness_Shader = OCTANE_CreateShader(mat, item[2], "Metalness", c4d.OCT_MAT_SPECULAR_MAP_LINK, False)
                if Metalness_Shader:
                    Metalness_Shader[c4d.IMAGETEXTURE_GAMMA] = 1
                    Metalness_Shader[c4d.IMAGETEXTURE_MODE] = 1
                    if transform_node:
                        Metalness_Shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node
            # 创建normal设置
            elif item[1] == "normal":
                mat[c4d.OCT_MAT_USE_NORMAL] = True
                Normal_Shader = OCTANE_CreateShader(mat, item[2], "Normals", c4d.OCT_MATERIAL_NORMAL_LINK, False)
                if Normal_Shader:
                    Normal_Shader[c4d.IMAGETEXTURE_GAMMA] = 1
                    if transform_node:
                        Normal_Shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node
            # 创建gloss设置
            elif item[1] == "gloss" and "roughness" not in maps_:
                mat[c4d.OCT_MAT_USE_ROUGHNESS] = True
                Gloss_Shader = OCTANE_CreateShader(mat, item[2], "Gloss", c4d.OCT_MATERIAL_ROUGHNESS_LINK, True)
                if Gloss_Shader:
                    Gloss_Shader[c4d.IMAGETEXTURE_GAMMA] = 1
                    Gloss_Shader[c4d.IMAGETEXTURE_MODE] = 1
                    if transform_node:
                        Gloss_Shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node
            # 创建roughness设置
            elif item[1] == "roughness":
                mat[c4d.OCT_MAT_USE_ROUGHNESS] = True
                Roughness_shader = OCTANE_CreateShader(mat, item[2], "Roughness", c4d.OCT_MATERIAL_ROUGHNESS_LINK, False)
                if Roughness_shader:
                    Roughness_shader[c4d.IMAGETEXTURE_MODE] = 1
                    if transform_node:
                        Roughness_shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node
            # 创建displacement设置
            elif item[1] == "displacement":
                try:
                    mat[c4d.OCT_MAT_USE_DISPLACEMENT] = False if has_geometry else True
                    c4d.CallButton(mat, c4d.ID_MATERIAL_ADD_DISPLACEMENT)
                    Displacement_shader = OCTANE_CreateShader(mat[c4d.OCT_MATERIAL_DISPLACEMENT_LINK], item[2], "Displacement", c4d.DISPLACEMENT_INPUT, False)
                    # Create_Bitmap(mat[c4d.OCT_MATERIAL_DISPLACEMENT_LINK], item[2], "Displacement", c4d.DISPLACEMENT_INPUT, False)
                    mat[c4d.OCT_MATERIAL_DISPLACEMENT_LINK][c4d.DISPLACEMENT_AMOUNT] = 1 if has_geometry else 10
                    mat[c4d.OCT_MATERIAL_DISPLACEMENT_LINK][c4d.DISPLACEMENT_MID] = 0.5
                    mat[c4d.OCT_MATERIAL_DISPLACEMENT_LINK][c4d.DISPLACEMENT_LEVELOFDETAIL] = previewSize
                    if Displacement_shader:
                        Displacement_shader[c4d.IMAGETEXTURE_GAMMA] = 1
                        if transform_node:
                            Displacement_shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node
                except:
                    pass
            # 创建opacity设置
            elif item[1] == "opacity":
                mat[c4d.OCT_MAT_USE_OPACITY] = True
                Opacity_shader = OCTANE_CreateShader(mat, item[2], "Opacity", c4d.OCT_MATERIAL_OPACITY_LINK, False)
                if Opacity_shader:
                    Opacity_shader[c4d.IMAGETEXTURE_GAMMA] = 1
                    Opacity_shader[c4d.IMAGETEXTURE_MODE] = 1
                    if transform_node:
                        Opacity_shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node
            # 创建translucency设置
            elif item[1] == "translucency":
                mat[c4d.OCT_MAT_USE_TRANSMISSION] = True
                Translucency_shader = OCTANE_CreateShader(mat, item[2], "Translucency", c4d.OCT_MATERIAL_TRANSMISSION_LINK, False)
                if Translucency_shader and transform_node:
                    Translucency_shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node
            elif item[1] == "ao":
                pass
            elif item[1] == "bump":
                mat[c4d.OCT_MAT_USE_BUMP] = True
                Bump_shader = OCTANE_CreateShader(mat, item[2], "Bump", c4d.OCT_MATERIAL_BUMP_LINK, False)
                if Bump_shader:
                    Bump_shader[c4d.IMAGETEXTURE_GAMMA] = 1
                    if transform_node:
                        Bump_shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node
            elif item[1] == "specular":
                mat[c4d.OCT_MAT_USE_SPECULAR] = True
                Specular_shader = OCTANE_CreateShader(mat, item[2], "Specular", c4d.OCT_MAT_SPECULAR_MAP_LINK, False)
                if Specular_shader:
                    Specular_shader[c4d.IMAGETEXTURE_GAMMA] = 1
                    Specular_shader[c4d.IMAGETEXTURE_MODE] = 1
                    if transform_node:
                        Specular_shader[c4d.IMAGETEXTURE_TRANSFORM_LINK] = transform_node

  
    except Exception as e:
        show_error_message("Bridge LiveLink Error: Failed to import the textures.")
        if(printExceptions):
            print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)
        return None

    # Update the material and add it to the current document
    mat.Update(True, True)
    doc.InsertMaterial(mat)
    return mat

# Create the octane texture
def OCTANE_CreateShader(mat, texPath, NAME, LINK, INV):
    shader = c4d.BaseList2D(1029508)
    shader[c4d.IMAGETEXTURE_FILE] = texPath
    shader[c4d.IMAGETEXTURE_INVERT] = INV
    shader.SetName(NAME)
    mat[LINK] = shader
    mat.InsertShader(shader)
    return shader

# 创建位图纹理/着色器
def Create_Bitmap(mat, texPath, NAME, LINK, INV):
    shader = c4d.BaseList2D(c4d.Xbitmap)
    shader[c4d.BITMAPSHADER_FILENAME] = texPath
    if INV:
        shader[c4d.BITMAPSHADER_BLACKPOINT] = 1
        shader[c4d.BITMAPSHADER_WHITEPOINT] = 0
    shader.SetName(NAME)
    mat[LINK] = shader
    mat.InsertShader(shader)
    return shader

#####################################################################################
#####################################################################################
#####################################################################################
#####################################################################################
#####################################################################################

# 将材质应用到几何体
def ApplyMaterialToGeometry (mat, imported_geo, applyToSelection, isOpaque, useDisplacement, current_geo_import):
    doc = c4d.documents.GetActiveDocument()
    # 创建纹理标签并插入材质
    if not ((applyToSelection and len(doc.GetActiveObjects(c4d.GETACTIVEOBJECTFLAGS_CHILDREN)) > 0) or len(imported_geo) > 0):
        tag = c4d.TextureTag()
        if tag and mat:
            tag[c4d.TEXTURETAG_MATERIAL] = mat
            tag[c4d.TEXTURETAG_PROJECTION] = 6
        return;

    rEngine = getRenderEngine()
    current_geo_import.append(imported_geo)
    doc = c4d.documents.GetActiveDocument()
    scene_geo = doc.GetActiveObjects(c4d.GETACTIVEOBJECTFLAGS_CHILDREN)

    try:
        if applyToSelection:
            
            for item in scene_geo:
                if item not in current_geo_import:
                    # 将材质应用到模型
                    tag = item.GetTag(c4d.Ttexture)
                    if tag == None:
                        tag = c4d.TextureTag()
                        if tag == None:
                            continue
                        item.InsertTag(tag)
                    if tag and mat:
                        tag.SetMaterial(mat)
                        tag[c4d.TEXTURETAG_PROJECTION] = 6
                    AddTagsToGeometry(rEngine, item, useDisplacement, isOpaque, False)
                

    except Exception as e:
        show_error_message("Bridge LiveLink Error: Failed to apply texture to the selected objects.")
        if(printExceptions):
            print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)
        return None

    try:
        for item in imported_geo:
            # 将材质应用到模型
            tag = item.GetTag(c4d.Ttexture)
            if tag == None:
                tag = c4d.TextureTag()
                if tag == None:
                    continue
                item.InsertTag(tag)
            if tag and mat:
                tag.SetMaterial(mat)
                tag[c4d.TEXTURETAG_PROJECTION] = 6
            AddTagsToGeometry(rEngine, item, useDisplacement, isOpaque, True)

    except Exception as e:
        show_error_message("Bridge LiveLink Error: Failed to apply material to the imported geometry.")
        if(printExceptions):
            print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)
        return None

# 根据渲染器为几何体添加标签
def AddTagsToGeometry(rEngine, item, useDisplacement, isOpaque, importedGeometry): 
    # Redshift
    if rEngine == 1036219:
        Rtag = c4d.BaseTag(1036222)
        if useDisplacement:
            Rtag[c4d.REDSHIFT_OBJECT_GEOMETRY_OVERRIDE] = True
            Rtag[c4d.REDSHIFT_OBJECT_GEOMETRY_SUBDIVISIONENABLED] = True
            Rtag[c4d.REDSHIFT_OBJECT_GEOMETRY_DISPLACEMENTENABLED] = True
            Rtag[c4d.REDSHIFT_OBJECT_GEOMETRY_SMOOTHSUBDIVISIONENABLED] = False
            Rtag[c4d.REDSHIFT_OBJECT_GEOMETRY_MAXDISPLACEMENT] = 1 if importedGeometry else 10
            Rtag[c4d.REDSHIFT_OBJECT_GEOMETRY_DISPLACEMENTSCALE] = 1 if importedGeometry else 10
            Rtag[c4d.REDSHIFT_OBJECT_GEOMETRY_OVERRIDE] = False
        item.InsertTag(Rtag)
    # Octane
    elif rEngine == 1029525:
        Otag = c4d.BaseTag(1029603)
        item.InsertTag(Otag)
        phong = item.GetTag(c4d.Tphong) # 检查对象上的phong标签
        if phong is not None:
            phong[c4d.PHONGTAG_PHONG_ANGLELIMIT] = False

    # Arnold
    elif rEngine == 1029988:
        Atag = c4d.BaseTag(1029989)
        Atag[363257074] = 1
        Atag[1150993202] = 1
        Atag[1039494868] = 1
        Atag[1635638890] = 0
        Atag[486485632] = False
        Atag[408131505] = isOpaque
        Atag[1039494868] = 1 if importedGeometry else 10
        Atag[1635638890] = 0.5 if importedGeometry else 5
        Atag[1150993202] = 3
        item.InsertTag(Atag)

# 刷新当前视图，使新材质在材质窗口中可见
def Refresh():
    c4d.EventAdd()

# 获取当前渲染引擎
def getRenderEngine():
    doc = c4d.documents.GetActiveDocument()
    RenderEngine = doc.GetActiveRenderData()[c4d.RDATA_RENDERENGINE]
    if RenderEngine == 1023342: RenderEngine = 0 # Physical
    return RenderEngine

def AddGeometry(filePath):

    doc = c4d.documents.GetActiveDocument()
    existing_geo = doc.GetObjects()

    c4d.documents.MergeDocument(doc, filePath, c4d.SCENEFILTER_OBJECTS, None)

    current_obj = doc.GetObjects()

    for i in current_obj:
        if i not in existing_geo:
            if (i.GetName() == "Game_Master"):
                baseName = os.path.basename(filePath)
                i.SetName(os.path.splitext(baseName)[0])

# 创建部分 - 消息数据处理
class CreationPart(c4d.plugins.MessageData):
    
    def CoreMessage(self, id, msg):
        if id == pluginID:
            # 确保当前没有写入场景，否则会阻止自定义线程
            c4d.StopAllThreads()

            index = 0

            # 获取全局容器
            bcWorld = c4d.GetWorldContainerInstance()

            # 获取存储设置的BaseContainer
            bcSetting = bcWorld.GetContainerInstance(pluginID)

            # 获取存储消息的BaseContainer
            bcPlugin = bcWorld.GetContainerInstance(BC_WORLD_ID)
            if not bcPlugin: return

            # 获取存储在索引中的数据
            bcData = bcPlugin[index]
            if not bcData: return

            # 根据BaseContainer的ID执行不同操作
            if bcData.GetId() == BC_IMPORT_MS_ASSET:
                print("Received data from Bridge")
                if(bcSetting != None):
                    MS_Importer(bcData[0], bcSetting[0], bcSetting[1], bcSetting[2])
                else:
                    MS_Importer(bcData[0], False, False, False)
            else:
                print ("unknow operation to do")

            # 数据处理完成，清理bc
            bcPlugin.RemoveData(index)

            # 通知C4D触发更新
            c4d.EventAdd()

        return True

# 对话框类
class DialogSetting(c4d.gui.GeDialog):
    
    def InitValues(self):
        # 获取全局容器
        bcWorld = c4d.GetWorldContainerInstance()

        # 获取存储设置的BaseContainer
        bcSetting = bcWorld.GetContainerInstance(pluginID)
        if not bcSetting: return True
        
        # 读取BaseContainer中存储的值
        self.SetBool(1001, bcSetting[0])
        self.SetBool(1002, bcSetting[1])
        self.SetBool(1003, bcSetting[2])

        return True

    # 定义布局
    def CreateLayout(self):

        self.SetTitle("Megascans Livelink v" + pluginVersion)

        self.GroupBegin(id=1, flags=c4d.BFH_SCALEFIT, rows=3, title=("Megascans Livelink v" + pluginVersion), cols=1, initw = 500)
        self.AddCheckbox(1001, c4d.BFH_CENTER, 300, 10, "Use EXRs when available")
        self.AddCheckbox(1002, c4d.BFH_CENTER, 300, 10, "Apply Material to Selection")
        self.AddCheckbox(1003, c4d.BFH_CENTER, 300, 10, "Enable Displacement")
        self.GroupEnd()
    
        return True

    def Command(self, id, msg):
        # 用户点击复选框时保存设置

        if id in [1001, 1002, 1003]:
            # 获取全局容器
            bcWorld = c4d.GetWorldContainerInstance()

            # 获取存储设置的BaseContainer
            bcSetting = bcWorld.GetContainerInstance(pluginID)
            if not bcSetting:
                bcSetting = c4d.BaseContainer()
                bcWorld[pluginID] = bcSetting
                bcSetting = bcWorld.GetContainerInstance(pluginID)

            # 存储设置到全局容器
            bcSetting[0] = self.GetBool(1001)
            bcSetting[1] = self.GetBool(1002)
            bcSetting[2] = self.GetBool(1003)
            
            return True

# CommandData插件，用于保持对话框活动
class CommandDataDlg(c4d.plugins.CommandData):
        dialog = None

        def Execute(self, doc):
            if self.dialog is None:
                self.dialog = DialogSetting()
            return self.dialog.Open(dlgtype=c4d.DLG_TYPE_ASYNC, pluginid=pluginIDCommandData, xpos=-1, ypos=-1, defaultw=200, defaulth=150)

        def RestoreLayout(self, sec_ref):
        # 管理对话框
            if self.dialog is None:
                self.dialog = DialogSetting()
            return self.dialog.Restore(pluginid=pluginIDCommandData, secret=sec_ref)

# 插件消息处理
def PluginMessage(id, data):
    global thread_
    
    # C4D启动时启动线程
    if id == c4d.C4DPL_PROGRAM_STARTED:
        thread_ = BGThread()
        thread_.Start()

    # C4D退出时清理线程和数据
    elif id == c4d.C4DPL_ENDACTIVITY:
       
        try:
            s = socket.socket();
            s.connect((host,port));
            data = "Bye Megascans";
            s.send(data.encode());
            s.close();
        except Exception as e:
            show_error_message("Bridge LiveLink Error: Failed to start the LiveLink.")
            if(printExceptions):
                print('Error Line : {}'.format(sys.exc_info()[-1].tb_lineno), type(e).__name__, e)

        if thread_:
            thread_.end = True
            thread_.End()

        # 清理全局容器
        bcWorld = c4d.GetWorldContainerInstance()
        bcWorld.RemoveData(BC_WORLD_ID)

def show_error_message (msg):
    gui.MessageDialog(msg)

# 主函数
def main():
    icon = c4d.bitmaps.BaseBitmap()
    ScriptPath = os.path.split(__file__)[0]
    iconPath = os.path.join(ScriptPath, "megascans_icon.jpg")
    icon.InitWith(iconPath)
    c4d.plugins.RegisterMessagePlugin(pluginID, "Data parser and importer.", 0, CreationPart())
    c4d.plugins.RegisterCommandPlugin(id=pluginIDCommandData, str="Megascans Livelink", help="Megascans Birdge - Cinema4D Livelink", info=0, dat=CommandDataDlg(), icon=icon)

# 执行main()
if __name__=='__main__':
    main()