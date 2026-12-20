"""给 QML 用的列表模型。每行是一个字典，按 key 增量更新，列表不会跳。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, Qt, Signal, Slot


class DictListModel(QAbstractListModel):
    countChanged = Signal()

    def __init__(self, roles: list[str], parent=None) -> None:
        super().__init__(parent)
        self._names = list(dict.fromkeys(["key", *roles]))
        self._role_of = {name: Qt.ItemDataRole.UserRole + 1 + i for i, name in enumerate(self._names)}
        self._name_of = {int(role): name for name, role in self._role_of.items()}
        self._rows: list[dict[str, Any]] = []

    def roleNames(self) -> dict[int, QByteArray]:
        return {role: QByteArray(name.encode()) for name, role in self._role_of.items()}

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        name = self._name_of.get(role)
        return self._rows[index.row()].get(name) if name else None

    @property
    def rows(self) -> list[dict[str, Any]]:
        return self._rows

    def row_of(self, key: str) -> int:
        for index, row in enumerate(self._rows):
            if row.get("key") == key:
                return index
        return -1

    def get_row(self, key: str) -> dict[str, Any] | None:
        index = self.row_of(key)
        return self._rows[index] if index >= 0 else None

    @Slot(int, result="QVariant")
    def get(self, index: int) -> dict[str, Any]:
        if 0 <= index < len(self._rows):
            return dict(self._rows[index])
        return {}

    def _clean(self, row: dict[str, Any]) -> dict[str, Any]:
        return {name: row.get(name) for name in self._names}

    def set_rows(self, rows: list[dict[str, Any]]) -> None:
        """按 key 对齐：删掉没有的、插入新的、改变了的只通知变化。"""
        fresh = [self._clean(row) for row in rows]
        new_keys = [row["key"] for row in fresh]
        old_keys = [row["key"] for row in self._rows]
        if new_keys[: len(old_keys)] == old_keys:
            for index in range(len(old_keys)):
                self._replace(index, fresh[index])
            if len(fresh) > len(old_keys):
                self.beginInsertRows(QModelIndex(), len(old_keys), len(fresh) - 1)
                self._rows.extend(fresh[len(old_keys) :])
                self.endInsertRows()
                self.countChanged.emit()
            return
        if len(set(new_keys)) != len(new_keys) or len(fresh) > 400:
            self.beginResetModel()
            self._rows = fresh
            self.endResetModel()
            self.countChanged.emit()
            return
        wanted = set(new_keys)
        index = len(self._rows) - 1
        while index >= 0:
            if self._rows[index]["key"] not in wanted:
                self.beginRemoveRows(QModelIndex(), index, index)
                self._rows.pop(index)
                self.endRemoveRows()
            index -= 1
        for target, row in enumerate(fresh):
            current = self.row_of(row["key"])
            if current == -1:
                self.beginInsertRows(QModelIndex(), target, target)
                self._rows.insert(target, row)
                self.endInsertRows()
                continue
            if current != target:
                self.beginMoveRows(QModelIndex(), current, current, QModelIndex(), target)
                moved = self._rows.pop(current)
                self._rows.insert(target, moved)
                self.endMoveRows()
            self._replace(target, row)
        self.countChanged.emit()

    def _replace(self, index: int, row: dict[str, Any]) -> None:
        current = self._rows[index]
        if current == row:
            return
        changed = [self._role_of[k] for k in self._names if current.get(k) != row.get(k)]
        self._rows[index] = row
        idx = self.index(index)
        self.dataChanged.emit(idx, idx, changed)

    def append(self, row: dict[str, Any]) -> None:
        self.beginInsertRows(QModelIndex(), len(self._rows), len(self._rows))
        self._rows.append(self._clean(row))
        self.endInsertRows()
        self.countChanged.emit()

    def remove(self, key: str) -> None:
        index = self.row_of(key)
        if index < 0:
            return
        self.beginRemoveRows(QModelIndex(), index, index)
        self._rows.pop(index)
        self.endRemoveRows()
        self.countChanged.emit()

    def update(self, key: str, **changes: Any) -> bool:
        index = self.row_of(key)
        if index < 0:
            return False
        row = self._rows[index]
        roles = []
        for name, value in changes.items():
            if name in self._role_of and row.get(name) != value:
                row[name] = value
                roles.append(self._role_of[name])
        if roles:
            idx = self.index(index)
            self.dataChanged.emit(idx, idx, roles)
        return True

    def clear(self) -> None:
        if not self._rows:
            return
        self.beginResetModel()
        self._rows = []
        self.endResetModel()
        self.countChanged.emit()
