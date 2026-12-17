"""User-resizable table columns that fit cell widgets, fill the table width, and are saved with the task."""

from gt.ui import qt_import as qt
from gt.ui import qt_utils

COLUMN_GAP = 8


class TableColumnSizer(qt.QtCore.QObject):
    """Makes every column of a widget table resizable while one fill column takes the remaining width.

    Columns start at the width of their cell widgets (QHeaderView's own fitting ignores cell widgets,
    so a spin box can be cropped). Dragging a divider moves the boundary between two columns: the
    column right of the divider gives or takes the width (the fill column, for the last divider).
    Widths are stored in the task's UI state; double-clicking a divider fits every column again.
    """

    def __init__(self, table, task, state_key, fill_column, parent=None):
        """Initializes the sizer and applies the saved or fitted widths.

        Args:
            table (QTableWidget): Table whose cells hold widgets.
            task (BatchTask): Task that owns the saved UI state.
            state_key (str): Key storing the column widths in the task's UI state.
            fill_column (int): Column that takes the width the other columns leave.
            parent (QObject, optional): Parent object.
        """
        super().__init__(parent)
        self.table = table
        self.task = task
        self.state_key = state_key
        self.fill_column = fill_column
        self.widths = {}
        self._applying = False
        header = table.horizontalHeader()
        header.setStretchLastSection(False)
        for column in range(table.columnCount()):
            header.setSectionResizeMode(column, qt.QtLib.QHeaderView.Interactive)
        header.sectionResized.connect(self.on_section_resized)
        header.sectionHandleDoubleClicked.connect(self.on_handle_double_clicked)
        table.viewport().installEventFilter(self)
        self.restore_widths()

    def get_task_ui_state(self, create=False):
        """Gets the UI state dictionary stored with the owning task.

        Args:
            create (bool, optional): Whether to create missing UI state data.

        Returns:
            dict: Mutable task-specific UI state.
        """
        task_ui_state = self.task.extra_data.get("ui_state")
        if not isinstance(task_ui_state, dict):
            if not create:
                return {}
            task_ui_state = {}
            self.task.extra_data["ui_state"] = task_ui_state
        return task_ui_state

    def get_fitted_width(self, column):
        """Gets the width that shows a column's header and every cell widget in full.

        Args:
            column (int): Column index.

        Returns:
            int: Width in pixels.
        """
        width = self.table.horizontalHeader().sectionSizeHint(column)
        for row in range(self.table.rowCount()):
            widget = self.table.cellWidget(row, column)
            if widget is not None:
                width = max(width, widget.sizeHint().width())
        return width + COLUMN_GAP

    def fit_widths(self):
        """Resets every fixed column to its fitted width."""
        self.widths = dict((column, self.get_fitted_width(column)) for column in range(self.table.columnCount())
                           if column != self.fill_column)

    def restore_widths(self):
        """Applies the saved widths, fitting columns without a saved width."""
        self.fit_widths()
        saved = self.get_task_ui_state().get(self.state_key)
        if isinstance(saved, dict):
            minimum = self.table.horizontalHeader().minimumSectionSize()
            for column in self.widths:
                try:
                    self.widths[column] = max(minimum, int(saved[str(column)]))
                except (KeyError, TypeError, ValueError):
                    continue
        self.apply_widths()

    def save_widths(self):
        """Stores the fixed column widths with the owning task."""
        self.get_task_ui_state(create=True)[self.state_key] = dict(
            (str(column), width) for column, width in self.widths.items())

    def apply_widths(self):
        """Resizes the fixed columns and gives the fill column the remaining width."""
        header = self.table.horizontalHeader()
        fill_width = max(header.minimumSectionSize(), self.table.viewport().width() - sum(self.widths.values()))
        self._applying = True
        try:
            for column, width in self.widths.items():
                header.resizeSection(column, width)
            header.resizeSection(self.fill_column, fill_width)
        finally:
            self._applying = False

    def on_section_resized(self, column, old_size, new_size):
        """Moves the dragged boundary: the next column (or the fill column) gives or takes the width.

        Args:
            column (int): Resized column.
            old_size (int): Previous width.
            new_size (int): New width.
        """
        if self._applying:
            return
        minimum = self.table.horizontalHeader().minimumSectionSize()
        neighbor = column + 1 if column + 1 < self.table.columnCount() else self.fill_column
        if column == self.fill_column:
            # The fill column's width is derived: dragging its divider resizes the column on its right.
            if neighbor in self.widths:
                self.widths[neighbor] = max(minimum, self.widths[neighbor] - (new_size - old_size))
        else:
            self.widths[column] = max(minimum, new_size)
            if neighbor in self.widths and neighbor != column:
                self.widths[neighbor] = max(minimum, self.widths[neighbor] - (new_size - old_size))
        self.apply_widths()
        self.save_widths()

    def on_handle_double_clicked(self, column):
        """Fits every column again and forgets the saved widths.

        Args:
            column (int): Column whose divider was double-clicked.
        """
        self.fit_widths()
        self.get_task_ui_state(create=True).pop(self.state_key, None)
        self.apply_widths()

    def eventFilter(self, watched, event):
        """Refills the fill column when the table changes width.

        Args:
            watched (QObject): Object receiving the event.
            event (QEvent): Event.

        Returns:
            bool: Whether the event is consumed.
        """
        # Only the viewport is filtered, and it can receive events during table teardown.
        if event.type() == qt.QtCore.QEvent.Resize and qt_utils.is_qt_object_valid(self.table):
            self.apply_widths()
        return super().eventFilter(watched, event)
