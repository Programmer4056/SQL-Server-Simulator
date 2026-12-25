"""Shared record-grid selection; cell editing retains normal keyboard behavior."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QTableWidget


class RecordGrid(QTableWidget):
    deleteRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

    def selected_record_rows(self, record_count):
        return sorted({i.row() for i in self.selectedIndexes()
                       if 0 <= i.row() < record_count})

    def select_context_target(self, pos, record_count):
        index = self.indexAt(pos)
        row = index.row()
        if not index.isValid() or row >= record_count:
            return []
        rows = self.selected_record_rows(record_count)
        if row not in rows:
            self.clearSelection()
            self.setCurrentCell(row, index.column())
            return [row]
        return rows

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if (event.key() == Qt.Key.Key_Delete
                and event.modifiers() in (Qt.KeyboardModifier.NoModifier,
                                          Qt.KeyboardModifier.KeypadModifier)
                and self.state() != QAbstractItemView.State.EditingState):
            event.accept()
            if not event.isAutoRepeat():
                self.deleteRequested.emit()
            return
        super().keyPressEvent(event)
