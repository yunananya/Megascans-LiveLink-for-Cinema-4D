# Megascans LiveLink for Cinema 4D

## 简介

Megascans LiveLink 是一个 Cinema 4D 插件，用于将 Quixel Bridge 的资产直接导入到 Cinema 4D 中。支持自动创建材质并应用贴图。

## 版本

- 插件版本: 2.0
- 作者: anuo
- 兼容版本: Cinema 4D R19 及以上 (已针对 C4D 2023 / Python 3 进行修复)

## 支持的渲染引擎

| 渲染引擎 | ID |
|---------|-----|
| Physical/Standard | 0 |
| Redshift | 1036219 |
| Arnold | 1029988 |
| Octane | 1029525 |

## 支持的贴图类型

- albedo (漫反射颜色)
- normal (法线)
- roughness (粗糙度)
- gloss (光泽度)
- metalness (金属度)
- specular (高光)
- bump (凹凸)
- ao (环境光遮蔽)
- displacement (置换)
- opacity (透明度)
- translucency (半透明)

## 安装方法

1. 将 `MSLiveLink` 文件夹复制到 Cinema 4D 的插件目录:
   - Windows: `C:\Program Files\MAXON\Cinema 4D 2023\plugins\`
   - macOS: `/Applications/MAXON/Cinema 4D 2023/plugins/`

2. 重启 Cinema 4D

## 使用方法

1. 打开 Quixel Bridge
2. 在 Bridge 中设置导出目标为 Cinema 4D
3. 选择资产并点击 "Export" 或 "Send to Cinema 4D"
4. 资产将自动导入到 Cinema 4D 中

## 设置选项

在 Cinema 4D 中点击插件菜单 "Megascans Livelink" 打开设置对话框:

- **Use EXRs when available**: 当可用时使用 EXR 格式的置换贴图
- **Apply Material to Selection**: 将材质应用到选中的对象
- **Enable Displacement**: 启用置换

## Python 3 兼容性修复

此版本已针对 Cinema 4D 2023 (Python 3.10) 进行以下修复:

1. 移除 `.encode('utf-8')` 调用，Python 3 字符串无需编码
2. 移除 `PyCObject_AsVoidPtr` (Python 2 API)
3. 将 `xrange` 改为 `range`
4. 添加 None 检查防止空对象错误
5. 修复 Octane 材质的 transform_node 初始化问题

## 文件结构

```
MSLiveLink/
├── megascans_livelink.pyp    # 主插件文件
├── megascans_icon.jpg        # 插件图标
└── README.md                 # 说明文件
```

## 技术细节

- 端口: 24420 (本地 Socket 通信)
- 插件 ID: 1051284 (从 Maxon PluginCafe 获取)

## 已知问题

1. Octane 渲染器的置换贴图可能需要手动调整
2. AO 贴图在 Octane 中暂未实现混合到 albedo

## 更新日志

### v2.0 (Python 3 兼容版)
- 修复 Python 3 兼容性问题
- 添加中文注释
- 修复多处 None 检查问题
- 添加 Octane 的 bump 和 specular 贴图支持

## 许可证

原作者 Quixel，Python 3 兼容版由 anuo 修复。
