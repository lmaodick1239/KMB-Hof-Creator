# -*- coding: utf-8 -*-

################################################################################
## Form generated from reading UI file 'Generation.ui'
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
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QProgressBar,
    QPushButton, QSizePolicy, QTextEdit, QVBoxLayout,
    QWidget)

class Ui_GenerationPanel(object):
    def setupUi(self, GenerationPanel):
        if not GenerationPanel.objectName():
            GenerationPanel.setObjectName(u"GenerationPanel")
        GenerationPanel.resize(900, 700)
        self.verticalLayout = QVBoxLayout(GenerationPanel)
        self.verticalLayout.setObjectName(u"verticalLayout")
        self.gridLayout_project = QGridLayout()
        self.gridLayout_project.setObjectName(u"gridLayout_project")
        self.label_project_root = QLabel(GenerationPanel)
        self.label_project_root.setObjectName(u"label_project_root")

        self.gridLayout_project.addWidget(self.label_project_root, 0, 0, 1, 1)

        self.lineEdit_project_root = QLineEdit(GenerationPanel)
        self.lineEdit_project_root.setObjectName(u"lineEdit_project_root")
        self.lineEdit_project_root.setReadOnly(True)

        self.gridLayout_project.addWidget(self.lineEdit_project_root, 0, 1, 1, 1)

        self.label_audio_root = QLabel(GenerationPanel)
        self.label_audio_root.setObjectName(u"label_audio_root")

        self.gridLayout_project.addWidget(self.label_audio_root, 1, 0, 1, 1)

        self.lineEdit_audio_root = QLineEdit(GenerationPanel)
        self.lineEdit_audio_root.setObjectName(u"lineEdit_audio_root")
        self.lineEdit_audio_root.setReadOnly(True)

        self.gridLayout_project.addWidget(self.lineEdit_audio_root, 1, 1, 1, 1)

        self.label_asset_root = QLabel(GenerationPanel)
        self.label_asset_root.setObjectName(u"label_asset_root")

        self.gridLayout_project.addWidget(self.label_asset_root, 2, 0, 1, 1)

        self.lineEdit_asset_root = QLineEdit(GenerationPanel)
        self.lineEdit_asset_root.setObjectName(u"lineEdit_asset_root")
        self.lineEdit_asset_root.setReadOnly(True)

        self.gridLayout_project.addWidget(self.lineEdit_asset_root, 2, 1, 1, 1)

        self.label_fare_source_label = QLabel(GenerationPanel)
        self.label_fare_source_label.setObjectName(u"label_fare_source_label")

        self.gridLayout_project.addWidget(self.label_fare_source_label, 3, 0, 1, 1)

        self.label_fare_source = QLabel(GenerationPanel)
        self.label_fare_source.setObjectName(u"label_fare_source")

        self.gridLayout_project.addWidget(self.label_fare_source, 3, 1, 1, 1)


        self.verticalLayout.addLayout(self.gridLayout_project)

        self.line_1 = QFrame(GenerationPanel)
        self.line_1.setObjectName(u"line_1")
        self.line_1.setFrameShape(QFrame.Shape.HLine)
        self.line_1.setFrameShadow(QFrame.Shadow.Sunken)

        self.verticalLayout.addWidget(self.line_1)

        self.horizontalLayout_main = QHBoxLayout()
        self.horizontalLayout_main.setObjectName(u"horizontalLayout_main")
        self.verticalLayout_route_selection = QVBoxLayout()
        self.verticalLayout_route_selection.setObjectName(u"verticalLayout_route_selection")
        self.label_route_selection = QLabel(GenerationPanel)
        self.label_route_selection.setObjectName(u"label_route_selection")
        font = QFont()
        font.setBold(True)
        self.label_route_selection.setFont(font)

        self.verticalLayout_route_selection.addWidget(self.label_route_selection)

        self.horizontalLayout_search = QHBoxLayout()
        self.horizontalLayout_search.setObjectName(u"horizontalLayout_search")
        self.label_route_search = QLabel(GenerationPanel)
        self.label_route_search.setObjectName(u"label_route_search")

        self.horizontalLayout_search.addWidget(self.label_route_search)

        self.lineEdit_route_search = QLineEdit(GenerationPanel)
        self.lineEdit_route_search.setObjectName(u"lineEdit_route_search")

        self.horizontalLayout_search.addWidget(self.lineEdit_route_search)


        self.verticalLayout_route_selection.addLayout(self.horizontalLayout_search)

        self.listWidget_routes = QListWidget(GenerationPanel)
        self.listWidget_routes.setObjectName(u"listWidget_routes")
        self.listWidget_routes.setMinimumSize(QSize(200, 150))

        self.verticalLayout_route_selection.addWidget(self.listWidget_routes)

        self.horizontalLayout_variant = QHBoxLayout()
        self.horizontalLayout_variant.setObjectName(u"horizontalLayout_variant")
        self.label_bound = QLabel(GenerationPanel)
        self.label_bound.setObjectName(u"label_bound")

        self.horizontalLayout_variant.addWidget(self.label_bound)

        self.comboBox_bound = QComboBox(GenerationPanel)
        self.comboBox_bound.setObjectName(u"comboBox_bound")

        self.horizontalLayout_variant.addWidget(self.comboBox_bound)


        self.verticalLayout_route_selection.addLayout(self.horizontalLayout_variant)

        self.horizontalLayout_route_type = QHBoxLayout()
        self.horizontalLayout_route_type.setObjectName(u"horizontalLayout_route_type")
        self.label_route_type = QLabel(GenerationPanel)
        self.label_route_type.setObjectName(u"label_route_type")

        self.horizontalLayout_route_type.addWidget(self.label_route_type)

        self.comboBox_route_type = QComboBox(GenerationPanel)
        self.comboBox_route_type.setObjectName(u"comboBox_route_type")

        self.horizontalLayout_route_type.addWidget(self.comboBox_route_type)


        self.verticalLayout_route_selection.addLayout(self.horizontalLayout_route_type)

        self.groupBox_preview = QGroupBox(GenerationPanel)
        self.groupBox_preview.setObjectName(u"groupBox_preview")
        self.verticalLayout_preview = QVBoxLayout(self.groupBox_preview)
        self.verticalLayout_preview.setObjectName(u"verticalLayout_preview")
        self.textEdit_route_preview = QTextEdit(self.groupBox_preview)
        self.textEdit_route_preview.setObjectName(u"textEdit_route_preview")
        self.textEdit_route_preview.setReadOnly(True)
        self.textEdit_route_preview.setMaximumSize(QSize(16777215, 80))

        self.verticalLayout_preview.addWidget(self.textEdit_route_preview)


        self.verticalLayout_route_selection.addWidget(self.groupBox_preview)

        self.pushButton_add_to_list = QPushButton(GenerationPanel)
        self.pushButton_add_to_list.setObjectName(u"pushButton_add_to_list")
        self.pushButton_add_to_list.setEnabled(False)

        self.verticalLayout_route_selection.addWidget(self.pushButton_add_to_list)


        self.horizontalLayout_main.addLayout(self.verticalLayout_route_selection)

        self.verticalLayout_generation_list = QVBoxLayout()
        self.verticalLayout_generation_list.setObjectName(u"verticalLayout_generation_list")
        self.label_generation_list = QLabel(GenerationPanel)
        self.label_generation_list.setObjectName(u"label_generation_list")
        self.label_generation_list.setFont(font)

        self.verticalLayout_generation_list.addWidget(self.label_generation_list)

        self.listWidget_generation_queue = QListWidget(GenerationPanel)
        self.listWidget_generation_queue.setObjectName(u"listWidget_generation_queue")
        self.listWidget_generation_queue.setMinimumSize(QSize(300, 200))

        self.verticalLayout_generation_list.addWidget(self.listWidget_generation_queue)

        self.horizontalLayout_queue_actions = QHBoxLayout()
        self.horizontalLayout_queue_actions.setObjectName(u"horizontalLayout_queue_actions")
        self.pushButton_human_review = QPushButton(GenerationPanel)
        self.pushButton_human_review.setObjectName(u"pushButton_human_review")

        self.horizontalLayout_queue_actions.addWidget(self.pushButton_human_review)

        self.pushButton_remove_from_list = QPushButton(GenerationPanel)
        self.pushButton_remove_from_list.setObjectName(u"pushButton_remove_from_list")
        self.pushButton_remove_from_list.setEnabled(False)

        self.horizontalLayout_queue_actions.addWidget(self.pushButton_remove_from_list)

        self.pushButton_clear_list = QPushButton(GenerationPanel)
        self.pushButton_clear_list.setObjectName(u"pushButton_clear_list")
        self.pushButton_clear_list.setEnabled(False)

        self.horizontalLayout_queue_actions.addWidget(self.pushButton_clear_list)


        self.verticalLayout_generation_list.addLayout(self.horizontalLayout_queue_actions)

        self.groupBox_families = QGroupBox(GenerationPanel)
        self.groupBox_families.setObjectName(u"groupBox_families")
        self.gridLayout_families = QGridLayout(self.groupBox_families)
        self.gridLayout_families.setObjectName(u"gridLayout_families")
        self.checkBox_audio = QCheckBox(self.groupBox_families)
        self.checkBox_audio.setObjectName(u"checkBox_audio")
        self.checkBox_audio.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_audio, 0, 0, 1, 1)

        self.checkBox_led8 = QCheckBox(self.groupBox_families)
        self.checkBox_led8.setObjectName(u"checkBox_led8")
        self.checkBox_led8.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_led8, 0, 1, 1, 1)

        self.checkBox_led6 = QCheckBox(self.groupBox_families)
        self.checkBox_led6.setObjectName(u"checkBox_led6")
        self.checkBox_led6.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_led6, 1, 0, 1, 1)

        self.checkBox_dpip_8word = QCheckBox(self.groupBox_families)
        self.checkBox_dpip_8word.setObjectName(u"checkBox_dpip_8word")
        self.checkBox_dpip_8word.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_dpip_8word, 1, 1, 1, 1)

        self.checkBox_dpip_3stop = QCheckBox(self.groupBox_families)
        self.checkBox_dpip_3stop.setObjectName(u"checkBox_dpip_3stop")
        self.checkBox_dpip_3stop.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_dpip_3stop, 2, 0, 1, 1)

        self.checkBox_dpip_5stop = QCheckBox(self.groupBox_families)
        self.checkBox_dpip_5stop.setObjectName(u"checkBox_dpip_5stop")
        self.checkBox_dpip_5stop.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_dpip_5stop, 2, 1, 1, 1)

        self.checkBox_dpip_long_route = QCheckBox(self.groupBox_families)
        self.checkBox_dpip_long_route.setObjectName(u"checkBox_dpip_long_route")
        self.checkBox_dpip_long_route.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_dpip_long_route, 3, 0, 1, 1)

        self.checkBox_dpip_long_color = QCheckBox(self.groupBox_families)
        self.checkBox_dpip_long_color.setObjectName(u"checkBox_dpip_long_color")
        self.checkBox_dpip_long_color.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_dpip_long_color, 3, 1, 1, 1)

        self.checkBox_dpip_long_dot = QCheckBox(self.groupBox_families)
        self.checkBox_dpip_long_dot.setObjectName(u"checkBox_dpip_long_dot")
        self.checkBox_dpip_long_dot.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_dpip_long_dot, 4, 0, 1, 1)

        self.checkBox_dpip_long_stop_list = QCheckBox(self.groupBox_families)
        self.checkBox_dpip_long_stop_list.setObjectName(u"checkBox_dpip_long_stop_list")
        self.checkBox_dpip_long_stop_list.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_dpip_long_stop_list, 4, 1, 1, 1)

        self.checkBox_hof = QCheckBox(self.groupBox_families)
        self.checkBox_hof.setObjectName(u"checkBox_hof")
        self.checkBox_hof.setChecked(True)

        self.gridLayout_families.addWidget(self.checkBox_hof, 5, 0, 1, 1)


        self.verticalLayout_generation_list.addWidget(self.groupBox_families)

        self.horizontalLayout_actions = QHBoxLayout()
        self.horizontalLayout_actions.setObjectName(u"horizontalLayout_actions")
        self.pushButton_generate = QPushButton(GenerationPanel)
        self.pushButton_generate.setObjectName(u"pushButton_generate")
        self.pushButton_generate.setEnabled(False)
        self.pushButton_generate.setMinimumHeight(40)
        self.pushButton_generate.setFont(font)

        self.horizontalLayout_actions.addWidget(self.pushButton_generate)

        self.pushButton_cancel = QPushButton(GenerationPanel)
        self.pushButton_cancel.setObjectName(u"pushButton_cancel")
        self.pushButton_cancel.setEnabled(False)

        self.horizontalLayout_actions.addWidget(self.pushButton_cancel)


        self.verticalLayout_generation_list.addLayout(self.horizontalLayout_actions)


        self.horizontalLayout_main.addLayout(self.verticalLayout_generation_list)


        self.verticalLayout.addLayout(self.horizontalLayout_main)

        self.progressBar_generation = QProgressBar(GenerationPanel)
        self.progressBar_generation.setObjectName(u"progressBar_generation")
        self.progressBar_generation.setValue(0)
        self.progressBar_generation.setTextVisible(True)

        self.verticalLayout.addWidget(self.progressBar_generation)

        self.textEdit_status = QTextEdit(GenerationPanel)
        self.textEdit_status.setObjectName(u"textEdit_status")
        self.textEdit_status.setReadOnly(True)
        self.textEdit_status.setMaximumSize(QSize(16777215, 100))

        self.verticalLayout.addWidget(self.textEdit_status)


        self.retranslateUi(GenerationPanel)

        QMetaObject.connectSlotsByName(GenerationPanel)
    # setupUi

    def retranslateUi(self, GenerationPanel):
        GenerationPanel.setWindowTitle(QCoreApplication.translate("GenerationPanel", u"Generation Control", None))
        self.label_project_root.setText(QCoreApplication.translate("GenerationPanel", u"Project:", None))
        self.label_audio_root.setText(QCoreApplication.translate("GenerationPanel", u"Audio:", None))
        self.label_asset_root.setText(QCoreApplication.translate("GenerationPanel", u"Assets:", None))
        self.label_fare_source_label.setText(QCoreApplication.translate("GenerationPanel", u"Fare Source:", None))
        self.label_fare_source.setText(QCoreApplication.translate("GenerationPanel", u"Loading...", None))
        self.label_route_selection.setText(QCoreApplication.translate("GenerationPanel", u"Step 1: Select Routes", None))
        self.label_route_search.setText(QCoreApplication.translate("GenerationPanel", u"Search:", None))
        self.lineEdit_route_search.setPlaceholderText(QCoreApplication.translate("GenerationPanel", u"Filter routes...", None))
        self.label_bound.setText(QCoreApplication.translate("GenerationPanel", u"Direction:", None))
        self.label_route_type.setText(QCoreApplication.translate("GenerationPanel", u"Type:", None))
        self.groupBox_preview.setTitle(QCoreApplication.translate("GenerationPanel", u"Preview", None))
        self.pushButton_add_to_list.setText(QCoreApplication.translate("GenerationPanel", u"Add to Generation List \u2192", None))
        self.label_generation_list.setText(QCoreApplication.translate("GenerationPanel", u"Step 2: Generation Queue", None))
#if QT_CONFIG(tooltip)
        self.listWidget_generation_queue.setToolTip(QCoreApplication.translate("GenerationPanel", u"Routes queued for generation. Select and click Remove to delete.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_human_review.setText(QCoreApplication.translate("GenerationPanel", u"Human review\u2026", None))
#if QT_CONFIG(tooltip)
        self.pushButton_human_review.setToolTip(QCoreApplication.translate("GenerationPanel", u"Edit fares and exact fare-source selections for queued or current routes.", None))
#endif // QT_CONFIG(tooltip)
        self.pushButton_remove_from_list.setText(QCoreApplication.translate("GenerationPanel", u"Remove Selected", None))
        self.pushButton_clear_list.setText(QCoreApplication.translate("GenerationPanel", u"Clear All", None))
        self.groupBox_families.setTitle(QCoreApplication.translate("GenerationPanel", u"Step 3: Enable Families", None))
        self.checkBox_audio.setText(QCoreApplication.translate("GenerationPanel", u"Audio", None))
        self.checkBox_led8.setText(QCoreApplication.translate("GenerationPanel", u"LED 8-word", None))
        self.checkBox_led6.setText(QCoreApplication.translate("GenerationPanel", u"LED 6-word", None))
        self.checkBox_dpip_8word.setText(QCoreApplication.translate("GenerationPanel", u"DPIP 8-word", None))
        self.checkBox_dpip_3stop.setText(QCoreApplication.translate("GenerationPanel", u"DPIP 3-stop", None))
        self.checkBox_dpip_5stop.setText(QCoreApplication.translate("GenerationPanel", u"DPIP 5-stop", None))
        self.checkBox_dpip_long_route.setText(QCoreApplication.translate("GenerationPanel", u"Long Route", None))
        self.checkBox_dpip_long_color.setText(QCoreApplication.translate("GenerationPanel", u"Long Color", None))
        self.checkBox_dpip_long_dot.setText(QCoreApplication.translate("GenerationPanel", u"Long Dot", None))
        self.checkBox_dpip_long_stop_list.setText(QCoreApplication.translate("GenerationPanel", u"Long Stop List", None))
        self.checkBox_hof.setText(QCoreApplication.translate("GenerationPanel", u"HOF Export", None))
        self.pushButton_generate.setText(QCoreApplication.translate("GenerationPanel", u"Generate All", None))
        self.pushButton_cancel.setText(QCoreApplication.translate("GenerationPanel", u"Cancel", None))
        self.textEdit_status.setPlaceholderText(QCoreApplication.translate("GenerationPanel", u"Status and warnings will appear here...", None))
    # retranslateUi

