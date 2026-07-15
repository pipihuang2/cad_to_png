"""
DWG 查看器 + ROI 导出 PNG 工具

功能：
1. 打开 DWG/DXF 文件并在窗口中显示（白底黑线）。
2. 鼠标拖拽框选 ROI（感兴趣区域）。
3. 将 ROI 区域内的图形导出为 PNG 图片（白色背景、黑色线条）。

依赖：
    pip install PySide6 ezdxf Pillow

外部工具：
    ODA File Converter（用于 DWG → DXF 转换）
    下载地址：https://www.opendesign.com/guestfiles/oda_file_converter
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import ezdxf
from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import QAction, QImage, QPainter, QPen, QColor, QBrush
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QToolBar,
    QVBoxLayout,
    QWidget,
    QLabel,
)
from ezdxf.addons import odafc
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.config import Configuration, ColorPolicy, BackgroundPolicy
from ezdxf.addons.drawing.pyqt import PyQtBackend


ODA_DOWNLOAD_URL = "https://www.opendesign.com/guestfiles/oda_file_converter"


def _find_odafc_executable() -> str | None:
    """自动搜索 ODA File Converter 可执行文件路径。"""
    candidates = [
        r"C:\Program Files\ODA",
        r"C:\Program Files (x86)\ODA",
    ]
    for base in candidates:
        if not os.path.isdir(base):
            continue
        for entry in os.listdir(base):
            exe_path = os.path.join(base, entry, "ODAFileConverter.exe")
            if os.path.isfile(exe_path):
                return exe_path
            # 有些版本 exe 名带版本号
            full_dir = os.path.join(base, entry)
            for fname in os.listdir(full_dir):
                if fname.lower().startswith("odafileconverter") and fname.lower().endswith(".exe"):
                    return os.path.join(full_dir, fname)
    return None


def load_cad_file(path: str) -> ezdxf.document.Drawing:
    """加载 DWG 或 DXF，返回 ezdxf 文档对象。

    对 DWG 文件会调用 ODA File Converter 先转成 DXF。
    若路径含非 ASCII 字符导致转换失败，则先复制到 ASCII 临时目录再转换。
    """
    lower = path.lower()
    if lower.endswith(".dxf"):
        return ezdxf.readfile(path)

    if not lower.endswith(".dwg"):
        raise ValueError("仅支持 .dwg 或 .dxf 文件")

    # 如果 ezdxf 没找到 ODA，尝试自动搜索带版本号的安装目录
    oda_exe = ezdxf.options.get("odafc-addon", "win_exec_path")
    if not oda_exe or not os.path.isfile(oda_exe):
        oda_exe = _find_odafc_executable()
        if oda_exe:
            ezdxf.options.set("odafc-addon", "win_exec_path", oda_exe)

    # 先尝试直接转换读取
    last_error: Exception | None = None
    try:
        return odafc.readfile(path)
    except odafc.ODAFCNotInstalledError:
        # ODA 未安装，直接向上抛出，让外层提示用户
        raise
    except Exception as exc:
        last_error = exc

    # 兜底：复制到纯 ASCII 临时目录再转换（解决中文路径兼容问题）
    tmp_dir = tempfile.mkdtemp(prefix="cad_to_png_")
    try:
        ascii_input = os.path.join(tmp_dir, "input.dwg")
        shutil.copy2(path, ascii_input)
        return odafc.readfile(ascii_input)
    except Exception as exc:
        last_error = exc
        raise RuntimeError(
            f"DWG 转换失败。ODA 路径：{ezdxf.options.get('odafc-addon', 'win_exec_path')}\n"
            f"原始错误：{exc}"
        ) from exc
    finally:
        # 临时文件可以删除；odafc 内部可能已生成临时 DXF，也一并清理
        try:
            shutil.rmtree(tmp_dir)
        except Exception:
            pass


def render_doc_to_scene(doc: ezdxf.document.Drawing) -> QGraphicsScene:
    """把 DXF 文档渲染到 QGraphicsScene，配置为白底黑线。"""
    scene = QGraphicsScene()
    backend = PyQtBackend(scene)
    ctx = RenderContext(doc)
    config = Configuration(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.BLACK,
        lineweight_scaling=2.0,
    )
    frontend = Frontend(ctx, backend, config=config)
    frontend.draw_layout(doc.modelspace(), finalize=True)
    return scene


def export_roi_to_png(
    scene: QGraphicsScene,
    roi_rect: QRectF,
    roi_item: QGraphicsRectItem,
    out_path: str,
    target_width: int = 2000,
    flip_horizontal: bool = False,
    flip_vertical: bool = False,
) -> None:
    """将 scene 中 roi_rect 区域内的内容导出为 PNG，可选水平/垂直翻转。"""
    if roi_rect.isNull() or roi_rect.width() <= 0 or roi_rect.height() <= 0:
        raise ValueError("ROI 区域无效")

    scale = target_width / roi_rect.width()
    w = max(1, int(target_width))
    h = max(1, int(round(roi_rect.height() * scale)))

    image = QImage(w, h, QImage.Format_RGB32)
    image.fill(Qt.white)

    # 隐藏 ROI 红框，避免被渲染进 PNG
    roi_was_visible = roi_item.isVisible()
    roi_item.setVisible(False)

    try:
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        scene.render(painter, QRectF(0, 0, w, h), roi_rect)
        painter.end()
    finally:
        roi_item.setVisible(roi_was_visible)

    # 根据选项翻转图像
    if flip_horizontal or flip_vertical:
        image = image.mirrored(flip_horizontal, flip_vertical)

    if not image.save(out_path, "PNG"):
        raise RuntimeError(f"保存 PNG 失败：{out_path}")


class CadView(QGraphicsView):
    """支持缩放、平移、ROI 框选的自定义视图。"""

    roi_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene: QGraphicsScene | None = None
        self._roi_mode = False
        self._origin: QPointF | None = None
        self._roi_item: QGraphicsRectItem | None = None

        self.setRenderHint(QPainter.Antialiasing)
        self.setBackgroundBrush(Qt.white)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorUnderMouse)

    def set_scene(self, scene: QGraphicsScene) -> None:
        self._scene = scene
        self.setScene(scene)

    @property
    def roi_rect(self) -> QRectF | None:
        if self._roi_item is None:
            return None
        return self._roi_item.rect()

    @property
    def roi_item(self) -> QGraphicsRectItem | None:
        return self._roi_item

    def set_roi_mode(self, enabled: bool) -> None:
        self._roi_mode = enabled
        if enabled:
            self.setDragMode(QGraphicsView.NoDrag)
            self.setCursor(Qt.CrossCursor)
        else:
            self.setDragMode(QGraphicsView.ScrollHandDrag)
            self.unsetCursor()

    def _create_roi_item(self, rect: QRectF) -> QGraphicsRectItem:
        pen = QPen(QColor("red"))
        pen.setWidth(0)  # 0 表示以屏幕像素宽度绘制，缩放时保持 1px
        pen.setStyle(Qt.DashLine)
        brush = QBrush(QColor(255, 0, 0, 30))  # 半透明红色填充

        item = QGraphicsRectItem(rect)
        item.setPen(pen)
        item.setBrush(brush)
        item.setZValue(1000)
        return item

    def mousePressEvent(self, event) -> None:
        if self._roi_mode and event.button() == Qt.LeftButton:
            self._origin = self.mapToScene(event.pos())
            if self._scene is not None:
                if self._roi_item is not None:
                    self._scene.removeItem(self._roi_item)
                self._roi_item = self._create_roi_item(QRectF(self._origin, self._origin))
                self._scene.addItem(self._roi_item)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._roi_mode and self._origin is not None and self._roi_item is not None:
            current = self.mapToScene(event.pos())
            rect = QRectF(self._origin, current).normalized()
            self._roi_item.setRect(rect)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._roi_mode and self._origin is not None and self._roi_item is not None:
            current = self.mapToScene(event.pos())
            rect = QRectF(self._origin, current).normalized()
            self._roi_item.setRect(rect)
            self._origin = None
            self.roi_changed.emit()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        factor = 1.25 if event.angleDelta().y() > 0 else 0.8
        self.scale(factor, factor)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("DWG 查看器 + ROI 导出 PNG")
        self.resize(1200, 800)

        self._doc: ezdxf.document.Drawing | None = None
        self._file_path: str | None = None

        self._view = CadView()
        self._view.roi_changed.connect(self._on_roi_changed)

        # 状态栏/信息显示
        self._status_label = QLabel("就绪")
        self.statusBar().addWidget(self._status_label)

        # 分辨率输入
        self._width_edit = QLineEdit("6000")
        self._width_edit.setFixedWidth(80)

        # 翻转选项
        self._flip_h_checkbox = QCheckBox("左右翻转")
        self._flip_v_checkbox = QCheckBox("上下翻转")

        self._build_toolbar()
        self._build_central_widget()

    def _build_toolbar(self) -> None:
        toolbar = QToolBar()
        self.addToolBar(toolbar)

        open_action = QAction("打开文件", self)
        open_action.triggered.connect(self._open_file)
        toolbar.addAction(open_action)

        self._roi_action = QAction("框选 ROI", self)
        self._roi_action.setCheckable(True)
        self._roi_action.triggered.connect(self._toggle_roi)
        toolbar.addAction(self._roi_action)

        self._export_action = QAction("导出 PNG", self)
        self._export_action.setEnabled(False)
        self._export_action.triggered.connect(self._export_png)
        toolbar.addAction(self._export_action)

        toolbar.addWidget(QLabel("  导出宽度(px): "))
        toolbar.addWidget(self._width_edit)

        toolbar.addWidget(self._flip_h_checkbox)
        toolbar.addWidget(self._flip_v_checkbox)

    def _build_central_widget(self) -> None:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)
        self.setCentralWidget(container)

    def _set_status(self, text: str) -> None:
        self._status_label.setText(text)

    def _open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "打开 CAD 文件",
            "",
            "CAD 文件 (*.dwg *.dxf);;所有文件 (*.*)",
        )
        if not path:
            return

        self._load_file(path)

    def _load_file(self, path: str) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self._set_status(f"正在加载：{path}")
        try:
            doc = load_cad_file(path)
            scene = render_doc_to_scene(doc)

            self._doc = doc
            self._file_path = path
            self._view.set_scene(scene)
            self._view.fitInView(
                scene.itemsBoundingRect().adjusted(-1, -1, 1, 1),
                Qt.KeepAspectRatio,
            )

            self._export_action.setEnabled(False)
            self._set_status(f"已加载：{os.path.basename(path)}")
        except odafc.ODAFCNotInstalledError:
            QMessageBox.critical(
                self,
                "缺少 ODA File Converter",
                f"打开 DWG 文件需要先安装 ODA File Converter。\n\n下载地址：\n{ODA_DOWNLOAD_URL}",
            )
            self._set_status("ODA File Converter 未安装")
        except Exception as exc:
            QMessageBox.critical(self, "加载失败", f"无法加载文件：\n{exc}")
            self._set_status("加载失败")
        finally:
            QApplication.restoreOverrideCursor()

    def _toggle_roi(self, checked: bool) -> None:
        self._view.set_roi_mode(checked)
        if checked:
            self._set_status("ROI 模式：拖拽鼠标绘制矩形")
        else:
            self._set_status("平移模式：拖拽鼠标移动视图")

    def _on_roi_changed(self) -> None:
        rect = self._view.roi_rect
        if rect is not None and rect.width() > 0 and rect.height() > 0:
            self._export_action.setEnabled(True)
            self._set_status(
                f"ROI: {rect.width():.2f} x {rect.height():.2f}"
            )
        else:
            self._export_action.setEnabled(False)

    def _export_png(self) -> None:
        rect = self._view.roi_rect
        if rect is None or rect.width() <= 0 or rect.height() <= 0:
            QMessageBox.warning(self, "未选择 ROI", "请先框选 ROI 区域")
            return

        try:
            target_width = int(self._width_edit.text().strip())
            if target_width < 100:
                target_width = 100
        except ValueError:
            target_width = 2000

        default_name = "roi_export.png"
        if self._file_path:
            base = Path(self._file_path).stem
            default_name = f"{base}_roi.png"

        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出 PNG",
            default_name,
            "PNG 图片 (*.png)",
        )
        if not out_path:
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            export_roi_to_png(
                self._view.scene(),
                rect,
                self._view.roi_item,
                out_path,
                target_width=target_width,
                flip_horizontal=self._flip_h_checkbox.isChecked(),
                flip_vertical=self._flip_v_checkbox.isChecked(),
            )
            self._set_status(f"已导出：{out_path}")
            QMessageBox.information(self, "导出成功", f"PNG 已保存至：\n{out_path}")
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", f"导出 PNG 时出错：\n{exc}")
            self._set_status("导出失败")
        finally:
            QApplication.restoreOverrideCursor()


def main() -> None:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
