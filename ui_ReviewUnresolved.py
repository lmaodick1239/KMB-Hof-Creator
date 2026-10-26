# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'ReviewUnresolved.ui'
##
## Created by: Qt User Interface Compiler version 6.12.0
##
## WARNING! All changes made in this file will be lost when recompiling UI file!
################################################################################

from PySide6.QtCore import (QCoreApplication, QDate, QDateTime, QLocale,
    QMetaObject, QObject, QPoint, QRect,
    QSize, QTime, QUrl, Qt)
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor,
    QFont, QFontDatabase, QGradient, QIcon,
    QImage, QKeySequence, QLinearGradient, QPainter,
    QPalette, QPixmap, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QDialog,
    QDialogButtonBox, QHeaderView, QLabel, QSizePolicy,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

class Ui_ReviewDialog(object):
    def setupUi(self, ReviewDialog):
        if not ReviewDialog.objectName():
            ReviewDialog.setObjectName(u"ReviewDialog")
        ReviewDialog.resize(600, 400)
        self.verticalLayout = QVBoxLayout(ReviewDialog)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.label_title = QLabel(ReviewDialog)
        self.label_title.setObjectName(u"label_title")
        self.label_title.setWordWrap(True)

        self.verticalLayout.addWidget(self.label_title)

        self.tableWidget_fields = QTableWidget(ReviewDialog)
        if (self.tableWidget_fields.columnCount() < 4):
            self.tableWidget_fields.setColumnCount(4)
        __qtablewidgetitem = QTableWidgetItem()
        self.tableWidget_fields.setHorizontalHeaderItem(0, __qtablewidgetitem)
        __qtablewidgetitem1 = QTableWidgetItem()
        self.tableWidget_fields.setHorizontalHeaderItem(1, __qtablewidgetitem1)
        __qtablewidgetitem2 = QTableWidgetItem()
        self.tableWidget_fields.setHorizontalHeaderItem(2, __qtablewidgetitem2)
        __qtablewidgetitem3 = QTableWidgetItem()
        self.tableWidget_fields.setHorizontalHeaderItem(3, __qtablewidgetitem3)
        self.tableWidget_fields.setObjectName(u"tableWidget_fields")
        self.tableWidget_fields.setAlternatingRowColors(True)
        self.tableWidget_fields.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tableWidget_fields.setSelectionBehavior(QAbstractItemView.SelectRows)

        self.verticalLayout.addWidget(self.tableWidget_fields)

        self.label_warning = QLabel(ReviewDialog)
        self.label_warning.setObjectName(u"label_warning")
        self.label_warning.setWordWrap(True)

        self.verticalLayout.addWidget(self.label_warning)

        self.buttonBox = QDialogButtonBox(ReviewDialog)
        self.buttonBox.setObjectName(u"buttonBox")
        self.buttonBox.setStandardButtons(QDialogButtonBox.Cancel|QDialogButtonBox.Ok)

        self.verticalLayout.addWidget(self.buttonBox)


        self.retranslateUi(ReviewDialog)
        self.buttonBox.accepted.connect(ReviewDialog.accept)
        self.buttonBox.rejected.connect(ReviewDialog.reject)

        QMetaObject.connectSlotsByName(ReviewDialog)
    # setupUi

    def retranslateUi(self, ReviewDialog):
        ReviewDialog.setWindowTitle(QCoreApplication.translate("ReviewDialog", u"Review Unresolved HOF Fields", None))
        self.label_title.setText(QCoreApplication.translate("ReviewDialog", u"The following HOF fields require manual input:", None))
        ___qtablewidgetitem = self.tableWidget_fields.horizontalHeaderItem(0)
        ___qtablewidgetitem.setText(QCoreApplication.translate("ReviewDialog", u"Field", None))
        ___qtablewidgetitem1 = self.tableWidget_fields.horizontalHeaderItem(1)
        ___qtablewidgetitem1.setText(QCoreApplication.translate("ReviewDialog", u"Context", None))
        ___qtablewidgetitem2 = self.tableWidget_fields.horizontalHeaderItem(2)
        ___qtablewidgetitem2.setText(QCoreApplication.translate("ReviewDialog", u"Reason", None))
        ___qtablewidgetitem3 = self.tableWidget_fields.horizontalHeaderItem(3)
        ___qtablewidgetitem3.setText(QCoreApplication.translate("ReviewDialog", u"Value", None))
        self.label_warning.setText(QCoreApplication.translate("ReviewDialog", u"\u26a0\ufe0f These values are for this generation run only and will not be saved.", None))
        self.label_warning.setStyleSheet(QCoreApplication.translate("ReviewDialog", u"color: #856404; background-color: #fff3cd; padding: 8px; border-radius: 4px;", None))
    # retranslateUi

