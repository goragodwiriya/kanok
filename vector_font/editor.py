"""ตัวแก้รูปไอคอน — วาดและแก้เส้นทีละจุด

เครื่องมือ: เลือก/ย้าย (V) · ปากกา (P) · สี่เหลี่ยม (R) · วงรี (E)
- ลากจุดหรือ handle เพื่อย้าย · คลิกที่พื้นรูปเลือกทั้ง contour · ลากที่ว่างเลือกหลายจุด · Shift = เพิ่ม/ถอนการเลือก
- ดับเบิลคลิกจุด = สลับจุดโค้ง/จุดมุม · ปากกา: คลิก = จุดมุม, คลิกแล้วลาก = จุดโค้ง, คลิกจุดแรก = ปิดเส้น
- ล้อเมาส์ = ซูม · ปุ่มกลาง หรือ Space+ลาก = เลื่อนจอ · ลูกศร = ขยับ 1 หน่วย (Shift = ระยะตาราง)
- Esc / Enter = จบเส้นปากกา · ทุกการแก้ย้อนกลับได้ และยังไม่ลงชุดไอคอนจนกด "ใช้รูปนี้"

พิกัดเป็นพิกัดไอคอน (แกน y ชี้ลง) กรอบ em และเส้นฐานวาดตามที่ฟอนต์วางจริง (รวมการเลื่อนตาม grid)
"""
from __future__ import annotations

import copy
import math
from typing import Callable

from fontTools.pens.qtPen import QtPen
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QAction, QActionGroup, QColor, QGuiApplication, QKeySequence, QPainter, QPainterPath, QPen,
                           QTransform)
from PySide6.QtWidgets import (QCheckBox, QDialog, QDoubleSpinBox, QFrame, QHBoxLayout, QInputDialog, QLabel,
                               QPushButton, QSpinBox, QToolBar, QVBoxLayout, QWidget)

from . import msg, theme
from .glyph import Contour, Glyph, Node, Point, Ref
from .project import PATH_DATA, Icon, Project
from .theme import styled
from .widgets import SAMPLE_SIZES, render

HIT = 7.0           # ระยะ (พิกเซล) ที่ถือว่าคลิกโดนจุด/handle
NODE_R = 4.5
HANDLE_R = 3.5


def _dist(a: QPointF, b: QPointF) -> float:
    return math.hypot(a.x() - b.x(), a.y() - b.y())


class GlyphCanvas(QWidget):
    """พื้นที่วาด — ถือ Glyph ที่กำลังแก้ และเรียก before_change() ก่อนแก้ทุกครั้ง (ให้หน้าต่างเก็บไว้ย้อนกลับ)"""
    edited = Signal()                # แก้เสร็จหนึ่งครั้ง
    selection_changed = Signal()
    cursor_moved = Signal(float, float)

    def __init__(self, glyph: Glyph, top: float, height: float, baseline: float,
                 before_change: Callable[[], None], parent=None):
        super().__init__(parent)
        self.glyph = glyph
        self.top, self.em_height, self.baseline = top, height, baseline
        self.before_change = before_change
        self.selection: set[Ref] = set()
        self.tool = 'select'
        self.snap = True
        self.step = 16.0
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self.drag: dict | None = None
        self.pen_contour: int | None = None
        self.cursor: QPointF | None = None
        self.space = False
        self._fitted = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(520, 440)

    # ------------------------------------------------------------ พิกัด

    def screen(self, p: Point) -> QPointF:
        return QPointF(p[0] * self.zoom + self.pan.x(), p[1] * self.zoom + self.pan.y())

    def to_icon(self, q: QPointF) -> Point:
        return ((q.x() - self.pan.x()) / self.zoom, (q.y() - self.pan.y()) / self.zoom)

    def snapped(self, p: Point) -> Point:
        if not self.snap or self.step <= 0:
            return p
        s = self.step
        return (round(p[0] / s) * s, round(p[1] / s) * s)

    def em_rect(self) -> QRectF:
        return QRectF(0, self.top, self.glyph.width, self.em_height)

    def fit(self) -> None:
        r = self.em_rect()
        b = self.glyph.bounds()
        if b:
            r = r.united(QRectF(b[0], b[1], b[2] - b[0], b[3] - b[1]))
        m = 36
        if r.width() <= 0 or r.height() <= 0 or self.width() <= 2 * m:
            return
        self.zoom = min((self.width() - 2 * m) / r.width(), (self.height() - 2 * m) / r.height())
        self.pan = QPointF(self.width() / 2 - r.center().x() * self.zoom,
                           self.height() / 2 - r.center().y() * self.zoom)
        self.update()

    def resizeEvent(self, event):
        if not self._fitted:
            self._fitted = True
            self.fit()
        super().resizeEvent(event)

    def set_glyph(self, glyph: Glyph) -> None:
        """แทนรูปทั้งก้อน (ย้อนกลับ/ทำซ้ำ) — การเลือกและเส้นปากกาที่ค้างเลิกหมด"""
        self.glyph = glyph
        self.selection.clear()
        self.pen_contour = None
        self.drag = None
        self.selection_changed.emit()
        self.update()

    def qpath(self, indices=None) -> QPainterPath:
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        self.glyph.draw(QtPen(None, path), indices)
        return path

    # ------------------------------------------------------------ หาสิ่งที่คลิกโดน

    def hit(self, q: QPointF):
        for r in sorted(self.selection):
            n = self.glyph.node(r)
            for kind in ('cout', 'cin'):
                h = getattr(n, kind)
                if h and _dist(self.screen(h), q) <= HIT:
                    return kind, r
        best = None
        for ci, c in enumerate(self.glyph.contours):
            for ni, n in enumerate(c.nodes):
                d = _dist(self.screen(n.pos), q)
                if d <= HIT and (best is None or d < best[0]):
                    best = (d, (ci, ni))
        if best:
            return 'node', best[1]
        p = QPointF(*self.to_icon(q))
        for ci in reversed(range(len(self.glyph.contours))):
            if self.qpath({ci}).contains(p):
                return 'contour', ci
        return None

    # ------------------------------------------------------------ เมาส์

    def mousePressEvent(self, event):
        self.setFocus()
        q = event.position()
        if event.button() == Qt.MouseButton.MiddleButton or (event.button() == Qt.MouseButton.LeftButton
                                                              and self.space):
            self.drag = {'kind': 'pan', 'start': q, 'pan': QPointF(self.pan)}
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        p = self.to_icon(q)
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self.tool == 'pen':
            self._pen_press(q, p)
        elif self.tool in ('rect', 'ellipse'):
            start = self.snapped(p)
            self.drag = {'kind': 'shape', 'start': start, 'end': start}
        else:
            self._select_press(q, p, shift)
        self.selection_changed.emit()
        self.update()

    def _select_press(self, q: QPointF, p: Point, shift: bool):
        h = self.hit(q)
        if h is None:
            if not shift:
                self.selection.clear()
            self.drag = {'kind': 'band', 'start': q, 'end': q, 'base': set(self.selection)}
            return
        if h[0] in ('cin', 'cout'):
            self.drag = {'kind': 'handle', 'which': h[0], 'ref': h[1], 'moved': False}
            return
        refs = {h[1]} if h[0] == 'node' else self.glyph.refs({h[1]})
        if shift:
            if refs <= self.selection:
                self.selection -= refs
                return
            self.selection |= refs
        elif not refs <= self.selection:
            self.selection = set(refs)
        anchor = self.glyph.node(h[1]).pos if h[0] == 'node' else self.snapped(p)
        self.drag = {'kind': 'move', 'anchor': anchor, 'start': p, 'moved': False,
                     'orig': {r: copy.copy(self.glyph.node(r)) for r in self.selection}}

    def _pen_press(self, q: QPointF, p: Point):
        p = self.snapped(p)
        c = self.glyph.contours[self.pen_contour] if self.pen_contour is not None else None
        if c is not None and len(c.nodes) >= 2 and _dist(self.screen(c.nodes[0].pos), q) <= HIT:
            self.before_change()
            c.closed = True
            self.selection = self.glyph.refs({self.pen_contour})
            self.pen_contour = None
            self.edited.emit()
            return
        self.before_change()
        if c is None:
            self.glyph.contours.append(Contour([Node(*p)], closed=False))
            self.pen_contour = len(self.glyph.contours) - 1
            ref = (self.pen_contour, 0)
        else:
            c.nodes.append(Node(*p))
            ref = (self.pen_contour, len(c.nodes) - 1)
        self.selection = {ref}
        self.drag = {'kind': 'pen-handle', 'ref': ref}

    def mouseMoveEvent(self, event):
        q = event.position()
        p = self.to_icon(q)
        self.cursor = q
        self.cursor_moved.emit(*p)
        d = self.drag
        if d is None:
            if self.tool == 'pen' and self.pen_contour is not None:
                self.update()
            return
        kind = d['kind']
        if kind == 'pan':
            self.pan = d['pan'] + (q - d['start'])
        elif kind == 'move':
            target = self.snapped((d['anchor'][0] + p[0] - d['start'][0], d['anchor'][1] + p[1] - d['start'][1]))
            dx, dy = target[0] - d['anchor'][0], target[1] - d['anchor'][1]
            if not d['moved']:
                if abs(dx) < 1e-9 and abs(dy) < 1e-9:
                    return
                self.before_change()
                d['moved'] = True
            for r, o in d['orig'].items():
                n = self.glyph.node(r)
                n.x, n.y = o.x + dx, o.y + dy
                n.cin = (o.cin[0] + dx, o.cin[1] + dy) if o.cin else None
                n.cout = (o.cout[0] + dx, o.cout[1] + dy) if o.cout else None
        elif kind == 'handle':
            if not d['moved']:
                self.before_change()
                d['moved'] = True
            n = self.glyph.node(d['ref'])
            setattr(n, d['which'], p)
            if n.smooth:
                self._mirror(n, d['which'], keep_length=True)
        elif kind == 'pen-handle':
            n = self.glyph.node(d['ref'])
            if _dist(self.screen(n.pos), q) > 3:
                n.cout = p
                n.cin = (2 * n.x - p[0], 2 * n.y - p[1])
                n.smooth = True
        elif kind == 'band':
            d['end'] = q
            band = QRectF(d['start'], q).normalized()
            inside = {(ci, ni) for ci, c in enumerate(self.glyph.contours)
                      for ni, n in enumerate(c.nodes) if band.contains(self.screen(n.pos))}
            self.selection = d['base'] | inside
            self.selection_changed.emit()
        elif kind == 'shape':
            end = self.snapped(p)
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:   # สี่เหลี่ยมจัตุรัส / วงกลม
                sx, sy = end[0] - d['start'][0], end[1] - d['start'][1]
                side = max(abs(sx), abs(sy))
                end = (d['start'][0] + math.copysign(side, sx), d['start'][1] + math.copysign(side, sy))
            d['end'] = end
        self.update()

    @staticmethod
    def _mirror(n: Node, moved: str, keep_length: bool) -> None:
        """จุดโค้ง: หมุน handle อีกข้างให้อยู่แนวเดียวกับข้างที่ลาก (คงความยาวเดิม)"""
        other = 'cin' if moved == 'cout' else 'cout'
        h, o = getattr(n, moved), getattr(n, other)
        if h is None or o is None:
            return
        vx, vy = n.x - h[0], n.y - h[1]
        length = math.hypot(vx, vy)
        if length < 1e-9:
            return
        olen = math.hypot(o[0] - n.x, o[1] - n.y) if keep_length else length
        setattr(n, other, (n.x + vx / length * olen, n.y + vy / length * olen))

    def mouseReleaseEvent(self, event):
        d, self.drag = self.drag, None
        if d is None:
            return
        kind = d['kind']
        if kind in ('move', 'handle') and d['moved']:
            self.edited.emit()
        elif kind == 'pen-handle':
            self.edited.emit()
        elif kind == 'shape':
            (x0, y0), (x1, y1) = d['start'], d['end']
            if abs(x1 - x0) >= 1 and abs(y1 - y0) >= 1:
                self.before_change()
                add = self.glyph.add_rect if self.tool == 'rect' else self.glyph.add_ellipse
                self.selection = self.glyph.refs({add(x0, y0, x1, y1)})
                self.edited.emit()
        self.selection_changed.emit()
        self.update()

    def mouseDoubleClickEvent(self, event):
        if self.tool != 'select' or event.button() != Qt.MouseButton.LeftButton:
            return
        h = self.hit(event.position())
        if h and h[0] == 'node':
            self.before_change()
            n = self.glyph.node(h[1])
            self.glyph.set_smooth(h[1], not n.smooth)
            self.edited.emit()
            self.update()

    def wheelEvent(self, event):
        q = event.position()
        p = self.to_icon(q)
        self.zoom = min(60.0, max(0.02, self.zoom * 1.0015 ** event.angleDelta().y()))
        self.pan = QPointF(q.x() - p[0] * self.zoom, q.y() - p[1] * self.zoom)
        self.update()

    # ------------------------------------------------------------ คีย์บอร์ด

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        arrows = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if key in arrows and self.selection:
            step = self.step if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            dx, dy = arrows[key]
            self.before_change()
            self.glyph.move(self.selection, dx * step, dy * step)
            self.edited.emit()
            self.update()
            return
        if key == Qt.Key.Key_Escape:
            if self.pen_contour is not None:
                self.finish_pen()
            else:
                self.selection.clear()
                self.selection_changed.emit()
                self.update()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.pen_contour is not None:
            self.finish_pen()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space = False
            self.unsetCursor()
            return
        super().keyReleaseEvent(event)

    def finish_pen(self) -> None:
        """จบเส้นปากกา — ฟอนต์ต้องเป็นรูปปิด จึงปิดให้ (เส้นที่มีจุดเดียวลบทิ้ง)"""
        ci, self.pen_contour = self.pen_contour, None
        if ci is None or ci >= len(self.glyph.contours):
            return
        c = self.glyph.contours[ci]
        if len(c.nodes) < 2:
            del self.glyph.contours[ci]
            self.selection.clear()
        else:
            c.closed = True
        self.edited.emit()
        self.selection_changed.emit()
        self.update()

    def set_tool(self, tool: str) -> None:
        if self.pen_contour is not None:
            self.finish_pen()
        self.tool = tool
        self.setCursor(Qt.CursorShape.CrossCursor if tool != 'select' else Qt.CursorShape.ArrowCursor)

    # ------------------------------------------------------------ วาด

    def paintEvent(self, event):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(t.canvas))
        self._paint_grid(p, t)
        p.setTransform(QTransform(self.zoom, 0, 0, self.zoom, self.pan.x(), self.pan.y()))
        em = self.em_rect()
        p.setPen(QPen(QColor(t.strong), 0))
        p.drawRect(em)
        p.setPen(QPen(QColor(t.warning), 0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(-self.glyph.width * 0.15, self.baseline), QPointF(self.glyph.width * 1.15, self.baseline))
        p.setPen(QPen(QColor(t.accent), 0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(self.glyph.width, em.top()), QPointF(self.glyph.width, em.bottom()))
        path = self.qpath()
        fill = QColor(t.text)
        fill.setAlpha(46)
        p.fillPath(path, fill)
        outline = QPen(QColor(t.accent), 1.5)
        outline.setCosmetic(True)
        p.setPen(outline)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.resetTransform()
        self._paint_nodes(p, t)
        self._paint_tools(p, t)

    def _paint_grid(self, p: QPainter, t):
        spacing = self.step * self.zoom
        if spacing < 8:
            return
        x0, y0 = self.to_icon(QPointF(0, 0))
        x1, y1 = self.to_icon(QPointF(self.width(), self.height()))
        p.setPen(QPen(QColor(t.grid), 1))
        x = math.floor(x0 / self.step) * self.step
        while x <= x1:
            sx = self.screen((x, 0)).x()
            p.drawLine(QPointF(sx, 0), QPointF(sx, self.height()))
            x += self.step
        y = math.floor(y0 / self.step) * self.step
        while y <= y1:
            sy = self.screen((0, y)).y()
            p.drawLine(QPointF(0, sy), QPointF(self.width(), sy))
            y += self.step

    def _paint_nodes(self, p: QPainter, t):
        accent = QColor(t.accent)
        for r in self.selection:
            if r[0] >= len(self.glyph.contours) or r[1] >= len(self.glyph.contours[r[0]].nodes):
                continue
            n = self.glyph.node(r)
            s = self.screen(n.pos)
            for h in (n.cin, n.cout):
                if h:
                    hs = self.screen(h)
                    p.setPen(QPen(QColor(t.faint), 1))
                    p.drawLine(s, hs)
                    p.setPen(QPen(accent, 1.5))
                    p.setBrush(QColor(t.surface))
                    p.drawEllipse(hs, HANDLE_R, HANDLE_R)
        for ci, c in enumerate(self.glyph.contours):
            for ni, n in enumerate(c.nodes):
                s = self.screen(n.pos)
                selected = (ci, ni) in self.selection
                p.setPen(QPen(accent, 1.5))
                p.setBrush(accent if selected else QColor(t.surface))
                r = NODE_R + (1 if ni == 0 else 0)      # จุดแรกใหญ่กว่า (จุดเริ่มของ contour)
                if n.smooth:
                    p.drawEllipse(s, r, r)
                else:
                    p.drawRoundedRect(QRectF(s.x() - r, s.y() - r, 2 * r, 2 * r), 1.5, 1.5)

    def _paint_tools(self, p: QPainter, t):
        d = self.drag
        dash = QPen(QColor(t.accent), 1, Qt.PenStyle.DashLine)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if d and d['kind'] == 'band':
            band = QColor(t.accent)
            band.setAlpha(24)
            rect = QRectF(d['start'], d['end']).normalized()
            p.fillRect(rect, band)
            p.setPen(dash)
            p.drawRect(rect)
        elif d and d['kind'] == 'shape':
            p.setPen(dash)
            rect = QRectF(self.screen(d['start']), self.screen(d['end'])).normalized()
            p.drawRect(rect) if self.tool == 'rect' else p.drawEllipse(rect)
        if self.tool == 'pen' and self.pen_contour is not None and self.cursor is not None and d is None:
            c = self.glyph.contours[self.pen_contour]
            if c.nodes:
                p.setPen(dash)
                p.drawLine(self.screen(c.nodes[-1].pos), self.cursor)


class GlyphEditor(QDialog):
    """หน้าต่างแก้รูปไอคอนหนึ่งตัว — ผลอยู่ที่ result_paths / result_width เมื่อกด "ใช้รูปนี้" """

    def __init__(self, parent, project: Project, icon: Icon | None, title: str, others: list[Icon] = ()):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1180, 800)
        self.project = project
        self.others = [i for i in others if icon is None or i.code != icon.code]
        self.grid_cells = icon.grid if icon else 0
        glyph = Glyph.from_paths(icon.paths, icon.width) if icon else Glyph([], project.height)
        m = project.metrics
        shift = project.baseline_shift(self.grid_cells) / m.scale
        self.undo_stack: list[Glyph] = []
        self.redo_stack: list[Glyph] = []
        self.dirty = False
        self.result_paths: list[str] = []
        self.result_width = glyph.width

        self.canvas = GlyphCanvas(glyph, -shift, project.height, m.ascent / m.scale - shift, self._before_change)
        self.canvas.edited.connect(self._after_change)
        self.canvas.selection_changed.connect(self._update_info)
        self.canvas.cursor_moved.connect(lambda x, y: self.pos_label.setText(f'x {x:.0f}   y {y:.0f}'))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._header(title, icon))
        body = QHBoxLayout()
        body.setContentsMargins(12, 12, 12, 0)
        body.setSpacing(12)
        body.addWidget(self._tool_rail())
        frame = styled(QFrame(), card=True)
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(1, 1, 1, 1)
        inner.addWidget(self.canvas)
        body.addWidget(frame, 1)
        body.addWidget(self._side_panel())
        root.addLayout(body, 1)
        footer = QHBoxLayout()
        footer.setContentsMargins(16, 10, 12, 12)
        self.pos_label = styled(QLabel(), role='caption')
        footer.addWidget(self.pos_label)
        footer.addStretch()
        cancel = styled(QPushButton('ยกเลิก'), quiet=True)
        cancel.clicked.connect(self.reject)
        use = styled(QPushButton('ใช้รูปนี้'), primary=True)
        theme.bind(use, 'check', 'on_accent')
        use.setDefault(True)
        use.clicked.connect(self.accept)
        footer.addWidget(cancel)
        footer.addWidget(use)
        root.addLayout(footer)
        self._refresh()
        self.canvas.setFocus()

    # ------------------------------------------------------------ โครงหน้าจอ

    def _act(self, text: str, slot, shortcut=None, tip: str = '', icon: str = '') -> QAction:
        act = QAction(text, self)
        if icon:
            theme.bind(act, icon)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
            act.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        keys = act.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        act.setToolTip(f'{tip or text}' + (f'  ({keys})' if keys else ''))
        act.triggered.connect(slot)
        self.addAction(act)
        return act

    @staticmethod
    def _bar(vertical: bool = False) -> QToolBar:
        bar = QToolBar()
        bar.setIconSize(QSize(20, 20))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        if vertical:
            bar.setOrientation(Qt.Orientation.Vertical)
        return bar

    def _header(self, title: str, icon: Icon | None) -> QFrame:
        head = QFrame()
        head.setObjectName('Header')
        row = QHBoxLayout(head)
        row.setContentsMargins(16, 8, 12, 8)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(styled(QLabel(title.split(' — ')[-1]), role='title'))
        names.addWidget(styled(QLabel('แก้รูปไอคอน' if icon else 'วาดไอคอนใหม่'), role='caption'))
        row.addLayout(names)
        row.addStretch()
        bar = self._bar()
        self.act_undo = self._act('ย้อนกลับ', self.undo, QKeySequence.StandardKey.Undo, icon='undo-2')
        self.act_redo = self._act('ทำซ้ำ', self.redo, QKeySequence.StandardKey.Redo, icon='redo-2')
        groups = [
            [self.act_undo, self.act_redo],
            [self._act('ลบจุด', self.delete_nodes, QKeySequence.StandardKey.Delete, icon='trash-2'),
             self._act('จุดโค้ง/มุม', self.toggle_smooth, 'S', 'สลับจุดที่เลือกเป็นจุดโค้งต่อเนื่อง/จุดมุม', 'spline'),
             self._act('ตัด handle', self.retract, 'Shift+S', 'ตัด handle — ช่วงที่ติดจุดที่เลือกเป็นเส้นตรง',
                       'scissors'),
             self._act('กลับทิศ', self.reverse, 'Ctrl+R',
                       'กลับทิศ contour ที่เลือก — contour ในที่วนทิศตรงข้ามกับตัวนอกจะเป็นรู', 'arrow-right-left')],
            [self._act('รวม', lambda: self.boolean('union'), 'Ctrl+U',
                       'รวม contour ที่เลือก (ไม่เลือก = ทั้งรูป: ลบเส้นที่ซ้อนกัน รูยังเป็นรู)', 'squares-unite'),
             self._act('เจาะ', lambda: self.boolean('subtract'), 'Ctrl+J',
                       'เจาะ — contour ที่วาดทีหลังสุดในที่เลือก ลบออกจากที่เหลือ', 'squares-subtract'),
             self._act('ส่วนที่ซ้อน', lambda: self.boolean('intersect'), 'Ctrl+K',
                       'เหลือเฉพาะส่วนที่ contour ที่วาดทีหลังสุดซ้อนกับที่เหลือ', 'squares-intersect')],
            [self._act('พลิกซ้าย-ขวา', lambda: self.about('flip_h'), 'H', icon='flip-horizontal-2'),
             self._act('พลิกบน-ล่าง', lambda: self.about('flip_v'), 'Shift+H', icon='flip-vertical-2'),
             self._act('หมุนตามเข็ม 90°', lambda: self.about('rotate_cw'), ']', icon='rotate-cw'),
             self._act('หมุนทวนเข็ม 90°', lambda: self.about('rotate_ccw'), '[', icon='rotate-ccw'),
             self._act('จัดกลาง', self.center, 'C', 'ย้ายให้อยู่กลางกรอบไอคอน', 'crosshair')],
            [self._act('วาง SVG', self.paste_svg, QKeySequence.StandardKey.Paste,
                       'วางรูปจาก SVG หรือ path data ในคลิปบอร์ด', 'clipboard-paste'),
             self._act('เพิ่มจากไอคอน…', self.add_from_icon, 'Ctrl+Shift+A',
                       'คัดลอกรูปจากไอคอนอื่นในชุดมาประกอบ', 'shapes')],
        ]
        for i, group in enumerate(groups):
            if i:
                bar.addSeparator()
            bar.addActions(group)
        self._act('เลือกทุกจุด', self.select_all, QKeySequence.StandardKey.SelectAll)
        row.addWidget(bar)
        return head

    def _tool_rail(self) -> QFrame:
        rail = styled(QFrame(), card=True)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(6, 8, 6, 8)
        bar = self._bar(vertical=True)
        group = QActionGroup(self)
        self.tool_actions = {}
        for tool, text, key, icon_name in (('select', 'เลือก/ย้าย', 'V', 'mouse-pointer-2'),
                                           ('pen', 'ปากกา', 'P', 'pen-tool'),
                                           ('rect', 'สี่เหลี่ยม', 'R', 'square'),
                                           ('ellipse', 'วงรี', 'E', 'circle')):
            act = self._act(text, lambda _=False, t=tool: self.canvas.set_tool(t), key, icon=icon_name)
            act.setCheckable(True)
            group.addAction(act)
            bar.addAction(act)
            self.tool_actions[tool] = act
        self.tool_actions['select'].setChecked(True)
        bar.addSeparator()
        bar.addAction(self._act('พอดีจอ', self.canvas.fit, 'Ctrl+0', icon='maximize'))
        layout.addWidget(bar)
        layout.addStretch()
        return rail

    def _side_panel(self) -> QWidget:
        panel = styled(QFrame(), card=True)
        panel.setFixedWidth(270)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        layout.addWidget(styled(QLabel('ขนาดจริง'), role='h3'))
        well = styled(QFrame(), well=True)
        samples = QHBoxLayout(well)
        samples.setContentsMargins(10, 6, 10, 6)
        self.samples = []
        for size in SAMPLE_SIZES:
            label = QLabel()
            label.setFixedSize(size + 8, 56)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            label.setToolTip(f'{size}px')
            samples.addWidget(label)
            self.samples.append(label)
        samples.addStretch()
        layout.addWidget(well)
        layout.addSpacing(6)
        layout.addWidget(styled(QLabel('ความกว้าง'), role='h3'))
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(1, 8192)
        self.width_spin.setDecimals(0)
        self.width_spin.setValue(self.canvas.glyph.width)
        self.width_spin.setToolTip('ความกว้างของไอคอน (เส้นประสีหลัก)')
        self.width_spin.editingFinished.connect(self._width_changed)
        layout.addWidget(self.width_spin)
        layout.addWidget(styled(QLabel('ตาราง'), role='h3'))
        grid_row = QHBoxLayout()
        self.snap_check = QCheckBox('จับตาราง')
        self.snap_check.setChecked(True)
        self.snap_check.toggled.connect(self._snap_changed)
        self.step_spin = QSpinBox()
        self.step_spin.setRange(1, 256)
        self.step_spin.setValue(int(self.canvas.step))
        self.step_spin.setSuffix(' หน่วย')
        self.step_spin.valueChanged.connect(self._snap_changed)
        grid_row.addWidget(self.snap_check)
        grid_row.addWidget(self.step_spin, 1)
        layout.addLayout(grid_row)
        layout.addSpacing(6)
        self.info = styled(QLabel(), role='pill')
        layout.addWidget(self.info, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addSpacing(10)
        layout.addWidget(styled(QLabel('วิธีใช้'), role='h3'))
        help_text = styled(QLabel(
            'ลากจุด/handle เพื่อย้าย · คลิกพื้นรูปเลือกทั้งชิ้น · ลากที่ว่างเลือกหลายจุด · Shift เพิ่ม/ถอน'
            ' · ดับเบิลคลิกจุดสลับโค้ง/มุม\n\n'
            'ปากกา: คลิกเป็นจุดมุม คลิกลากเป็นจุดโค้ง คลิกจุดแรกปิดเส้น Esc/Enter จบ\n\n'
            'ล้อเมาส์ซูม · ปุ่มกลางหรือ Space+ลากเลื่อนจอ · ลูกศรขยับ (Shift ตามตาราง)\n\n'
            'รูต้องวนทิศตรงข้ามกับตัวนอก (กลับทิศ) หรือใช้ "เจาะ"'), role='caption')
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        layout.addStretch()
        return panel

    # ------------------------------------------------------------ ย้อนกลับ

    def _before_change(self) -> None:
        self.undo_stack.append(self.canvas.glyph.copy())
        del self.undo_stack[:-200]
        self.redo_stack.clear()
        self.dirty = True

    def _after_change(self) -> None:
        self._refresh()

    def _swap(self, source: list[Glyph], target: list[Glyph]) -> None:
        if not source:
            return
        target.append(self.canvas.glyph.copy())
        self.canvas.set_glyph(source.pop())
        self.width_spin.setValue(self.canvas.glyph.width)
        self.dirty = True
        self._refresh()

    def undo(self) -> None:
        self._swap(self.undo_stack, self.redo_stack)

    def redo(self) -> None:
        self._swap(self.redo_stack, self.undo_stack)

    # ------------------------------------------------------------ คำสั่ง

    def _selected_contours(self) -> list[int]:
        return sorted({ci for ci, _ in self.canvas.selection})

    def _apply(self, change, needs_selection: bool = False) -> None:
        if needs_selection and not self.canvas.selection:
            self.pos_label.setText('ยังไม่ได้เลือกจุด')
            return
        self.canvas.finish_pen() if self.canvas.pen_contour is not None else None
        self._before_change()
        try:
            change()
        except ValueError as e:
            self.canvas.set_glyph(self.undo_stack.pop())
            msg.info(self, 'ทำไม่ได้', str(e))
        self.canvas.update()
        self._refresh()

    def delete_nodes(self) -> None:
        def change():
            self.canvas.glyph.delete(self.canvas.selection)
            self.canvas.selection.clear()
        self._apply(change, needs_selection=True)

    def toggle_smooth(self) -> None:
        def change():
            sel = self.canvas.selection
            smooth = not all(self.canvas.glyph.node(r).smooth for r in sel)
            for r in sel:
                self.canvas.glyph.set_smooth(r, smooth)
        self._apply(change, needs_selection=True)

    def retract(self) -> None:
        self._apply(lambda: self.canvas.glyph.retract(self.canvas.selection), needs_selection=True)

    def reverse(self) -> None:
        indices = self._selected_contours() or list(range(len(self.canvas.glyph.contours)))
        self._apply(lambda: self.canvas.glyph.reverse(indices))

    def boolean(self, op: str) -> None:
        indices = self._selected_contours()
        if op == 'union' and not indices:
            indices = list(range(len(self.canvas.glyph.contours)))

        def change():
            made = self.canvas.glyph.boolean(op, indices)
            self.canvas.selection = self.canvas.glyph.refs(set(made))
        self._apply(change)

    def about(self, kind: str) -> None:
        sel = set(self.canvas.selection)
        self._apply(lambda: self.canvas.glyph.about(kind, sel or None))

    def center(self) -> None:
        sel = set(self.canvas.selection)
        g = self.canvas.glyph
        box = g.bounds(sel) if sel else g.bounds()
        if box is None:
            return
        dx = g.width / 2 - (box[0] + box[2]) / 2
        dy = self.project.height / 2 - (box[1] + box[3]) / 2
        self._apply(lambda: g.move(sel or g.refs(), dx, dy))

    def select_all(self) -> None:
        self.canvas.selection = self.canvas.glyph.refs()
        self.canvas.update()
        self._update_info()

    def _add_paths(self, paths: list[str]) -> None:
        contours = Glyph.from_paths(paths, self.canvas.glyph.width).contours
        if not contours:
            msg.info(self, 'เพิ่มรูป', 'ไม่มีรูปที่ใช้ได้')
            return

        def change():
            added = self.canvas.glyph.add_contours(contours)
            self.canvas.selection = self.canvas.glyph.refs(set(added))
        self._apply(change)

    def paste_svg(self) -> None:
        text = QGuiApplication.clipboard().text().strip()
        if '<svg' in text:
            try:
                from .importer import svg_to_icon
                icon = svg_to_icon(text, 'paste', self.project.height)
            except (ImportError, ValueError) as e:
                msg.info(self, 'วาง SVG', f'ใช้ไม่ได้: {e}')
                return
            self._add_paths(icon.paths)
        elif text and PATH_DATA.match(text):
            self._add_paths([text])
        else:
            msg.info(self, 'วาง SVG', 'คลิปบอร์ดไม่มี SVG หรือ path data')

    def add_from_icon(self) -> None:
        names = sorted(i.name for i in self.others)
        if not names:
            return
        name, ok = QInputDialog.getItem(self, 'เพิ่มรูปจากไอคอน', 'ไอคอน', names, 0, False)
        if ok:
            icon = next(i for i in self.others if i.name == name)
            self._add_paths(icon.paths)

    def _width_changed(self) -> None:
        value = self.width_spin.value()
        if abs(value - self.canvas.glyph.width) > 1e-6:
            self._apply(lambda: setattr(self.canvas.glyph, 'width', value))

    def _snap_changed(self) -> None:
        self.canvas.snap = self.snap_check.isChecked()
        self.canvas.step = float(self.step_spin.value())
        self.canvas.update()

    # ------------------------------------------------------------ แสดงผล

    def preview_icon(self) -> Icon:
        g = self.canvas.glyph
        raw = {'icon': {'paths': g.to_paths(), 'width': g.width, 'grid': self.grid_cells},
               'properties': {'name': 'preview', 'code': 0}}
        return Icon(raw, self.project.height)

    def _refresh(self) -> None:
        icon = self.preview_icon()
        dpr = self.devicePixelRatioF()
        for size, label in zip(SAMPLE_SIZES, self.samples):
            if icon.paths:
                label.setPixmap(render(self.project, icon, size, dpr=dpr))
            else:
                label.clear()
        self.act_undo.setEnabled(bool(self.undo_stack))
        self.act_redo.setEnabled(bool(self.redo_stack))
        self._update_info()

    def _update_info(self) -> None:
        g = self.canvas.glyph
        self.info.setText(f'{len(g.contours)} contour · {g.node_count()} จุด · เลือก {len(self.canvas.selection)}')

    # ------------------------------------------------------------ ปิด

    def accept(self) -> None:
        if self.canvas.pen_contour is not None:
            self.canvas.finish_pen()
        g = self.canvas.glyph
        g.close_all()
        paths = g.to_paths()
        if not paths:
            msg.warn(self, 'ยังไม่มีรูป', 'วาดหรือวางรูปก่อน')
            return
        self.result_paths, self.result_width = paths, g.width
        super().accept()

    def reject(self) -> None:
        if self.dirty and not msg.confirm(self, 'ทิ้งการแก้ไข', 'ปิดโดยไม่ใช้รูปที่แก้?', yes='ทิ้ง', danger=True):
            return
        super().reject()
