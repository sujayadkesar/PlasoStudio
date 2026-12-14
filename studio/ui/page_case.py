"""Wizard step 1: case details, output location and naming convention."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget

from studio import core, jobs

from .widgets import Card, ChipRow, PathPicker, form_grid, form_row, label


class CasePage(QWidget):
    title = "Case"

    def __init__(self, model):
        super().__init__()
        self.model = model
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)

        c = Card("Case details", "Identifies this run in folder names, reports and the manifest.", "report")
        g = form_grid()
        self.case_id = QLineEdit()
        self.case_id.setPlaceholderText("e.g. IR-2026-014")
        form_row(g, 0, "Case ID *", self.case_id)
        self.examiner = QLineEdit()
        self.examiner.setPlaceholderText("Your name")
        form_row(g, 1, "Examiner", self.examiner)
        self.description = QPlainTextEdit()
        self.description.setPlaceholderText("Optional: what this evidence is, incident summary, ticket reference…")
        self.description.setFixedHeight(80)
        form_row(g, 2, "Description", self.description)
        c.add(g)
        lay.addWidget(c)

        c2 = Card("Output location & naming", "Every run gets its own folder; nothing is ever overwritten.", "folder")
        g2 = form_grid()
        self.root = PathPicker("folder", "Folder where case output is written", caption="Output folder")
        form_row(g2, 0, "Output folder", self.root)
        self.job_tpl = QLineEdit()
        form_row(g2, 1, "Run folder", self.job_tpl, "Created inside the output folder. Use \\ for sub folders, e.g. {case}\\{datetime}")
        self.ev_tpl = QLineEdit()
        form_row(g2, 2, "Evidence folder", self.ev_tpl, "One per evidence item inside the run folder")
        self.file_tpl = QLineEdit()
        form_row(g2, 3, "File name prefix", self.file_tpl, "Prefix for .plaso, timelines and reports")
        c2.add(g2)
        self._focus = self.job_tpl
        for e in (self.job_tpl, self.ev_tpl, self.file_tpl):
            e.installEventFilter(self)
        c2.add(label("Insert token into the focused field:", "Faint"))
        c2.add(ChipRow({k: v for k, v in core.TOKENS.items()}, lambda: self._focus))
        row = QHBoxLayout()
        row.addWidget(label("Preview", "H3"))
        row.addStretch(1)
        self.space = label("", "Faint")
        row.addWidget(self.space)
        c2.add(row)
        self.preview = label("", "Mono", selectable=True)
        self.preview.setObjectName("Mono")
        self.preview.setStyleSheet("QLabel { padding: 10px; border-radius: 8px; }")
        c2.add(self.preview)
        lay.addWidget(c2)
        lay.addStretch(1)

        for w in (self.case_id, self.examiner, self.job_tpl, self.ev_tpl, self.file_tpl):
            w.textChanged.connect(self.update_preview)
        self.root.changed.connect(self.update_preview)

    def eventFilter(self, obj, ev):
        from PySide6.QtCore import QEvent
        if ev.type() == QEvent.FocusIn and isinstance(obj, QLineEdit):
            self._focus = obj
        return super().eventFilter(obj, ev)

    def load(self):
        m = self.model
        self._loading = True
        self.case_id.setText(m.case.get("case_id", ""))
        self.examiner.setText(m.case.get("examiner", ""))
        self.description.setPlainText(m.case.get("description", ""))
        self.root.setText(m.output_root)
        self.job_tpl.setText(m.naming.get("job_folder", ""))
        self.ev_tpl.setText(m.naming.get("evidence_folder", ""))
        self.file_tpl.setText(m.naming.get("file_prefix", ""))
        self._loading = False
        self.update_preview()

    def store(self):
        m = self.model
        m.case = {"case_id": self.case_id.text().strip(), "examiner": self.examiner.text().strip(),
                  "description": self.description.toPlainText().strip()}
        m.output_root = self.root.text()
        m.naming = {"job_folder": self.job_tpl.text().strip() or "{case}_{datetime}",
                    "evidence_folder": self.ev_tpl.text().strip() or "{seq}_{evidence}",
                    "file_prefix": self.file_tpl.text().strip() or "{case}_{evidence}"}

    def validate(self) -> list[str]:
        errs = []
        if not self.case_id.text().strip():
            errs.append("Enter a Case ID.")
        if not self.root.text():
            errs.append("Choose an output folder.")
        self.case_id.setProperty("invalid", not self.case_id.text().strip())
        self.case_id.style().unpolish(self.case_id)
        self.case_id.style().polish(self.case_id)
        return errs

    def update_preview(self):
        if getattr(self, "_loading", False):
            return
        self.store()
        m = self.model
        case = dict(m.case)
        case["case_id"] = case.get("case_id") or "CASE"
        lines = jobs.preview_layout(m.output_root or "C:\\Cases", m.naming, case, m.evidence[:3], m.profile_id)
        self.preview.setText("\n".join(lines))
        free = jobs.disk_free(m.output_root) if m.output_root else None
        self.space.setText(f"Free space on target: {core.human_bytes(free)}" if free is not None else "")
