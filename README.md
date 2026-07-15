# DWG 查看器 + ROI 导出 PNG 工具

## 功能

- 打开 `.dwg` / `.dxf` 文件并在窗口中显示（白底黑线）。
- 鼠标拖拽框选 ROI（感兴趣区域）。
- 将 ROI 区域内的图形导出为 PNG 图片（白色背景、黑色线条）。

## 环境要求

- Windows 10
- Python 3.10+

## 安装依赖

```bash
pip install -r requirements.txt
```

## 外部工具

打开 `.dwg` 文件需要 **ODA File Converter**（免费，支持命令行）：
 
- 下载地址：https://www.opendesign.com/guestfiles/oda_file_converter
- 安装后程序会自动调用，无需额外配置。
- 若安装在非默认路径，可在 `main.py` 中通过 `ezdxf.options` 指定路径。
- 代码库里有ODAFileConverter_QT6_vc16_amd64dll_27.1.msi 这个文件也可以直接安装使用

## 运行

```bash
python main.py
```

## 使用说明

1. 点击 **打开文件**，选择 `.dwg` 或 `.dxf` 文件。
2. 使用鼠标滚轮缩放，拖拽平移。
3. 点击 **框选 ROI**，在图上拖拽绘制红色虚线矩形。
4. 点击 **导出 PNG**，选择保存路径。
5. 可在工具栏修改导出宽度（默认 6000px）。
6. 工具栏提供 **左右翻转** 和 **上下翻转** 两个复选框，可同时勾选。
