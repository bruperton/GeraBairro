from pathlib import Path

from qgis.core import Qgis, QgsApplication, QgsMessageLog, QgsProject, QgsTask, QgsVectorLayer
from qgis.PyQt.QtCore import QUrl, pyqtSignal
from qgis.PyQt.QtGui import QDesktopServices, QIcon, QTextDocument
from qgis.PyQt.QtPrintSupport import QPrinter
from qgis.PyQt.QtWidgets import (
    QAction, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

TITLE = 'GeraBairro'
ICON = Path(__file__).with_name('icone.png')
GUIDE = Path(__file__).with_name('ajuda.html')


def open_local_file(path, parent):
    if not path.is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
        QMessageBox.warning(parent, TITLE, f'Não foi possível abrir o arquivo {path}.')


def export_guide_pdf(parent):
    filename, _ = QFileDialog.getSaveFileName(
        parent, 'Salvar guia como PDF', 'GeraBairro_guia.pdf', 'PDF (*.pdf)'
    )
    if not filename:
        return
    output = Path(filename)
    if output.suffix.lower() != '.pdf':
        output = output.with_name(output.name + '.pdf')
    if output.exists():
        QMessageBox.warning(parent, TITLE, 'Escolha um novo arquivo para salvar o guia.')
        return
    try:
        document = QTextDocument()
        document.setHtml(GUIDE.read_text(encoding='utf-8'))
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(str(output))
        document.print_(printer)
        if not output.is_file() or output.stat().st_size == 0:
            raise OSError('O arquivo PDF não foi gerado.')
    except OSError as exc:
        QMessageBox.warning(parent, TITLE, str(exc))


class Cancelled(Exception):
    pass


class BairrosTask(QgsTask):
    update = pyqtSignal(int, object)
    completed = pyqtSignal(bool, bool, str)

    def __init__(self, arguments):
        super().__init__(TITLE, QgsTask.CanCancel)
        self.arguments = arguments
        self.details = ''

    def check(self):
        if self.isCanceled():
            raise Cancelled()

    def report(self, value, text):
        self.setProgress(value)
        self.update.emit(value, text)

    def run(self):
        try:
            from .engine.pipeline import run
            self.details = run(*self.arguments, self.check, self.report)
        except Cancelled:
            return False
        except Exception as exc:
            self.details = str(exc) or type(exc).__name__
            return False
        self.setProgress(100)
        return True

    def finished(self, result):
        self.completed.emit(result, self.isCanceled(), self.details)


class FileField(QWidget):
    def __init__(self, title, filters, saving=False):
        super().__init__()
        self.title = title
        self.filters = filters
        self.saving = saving
        self.text = QLineEdit(self)
        self.browse = QPushButton('Procurar…', self)
        self.browse.clicked.connect(self.select)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.text, 1)
        row.addWidget(self.browse)

    def select(self):
        picker = QFileDialog.getSaveFileName if self.saving else QFileDialog.getOpenFileName
        filename, _ = picker(self, self.title, self.text.text(), self.filters)
        if filename:
            self.text.setText(filename)
            self.text.editingFinished.emit()

    def path(self):
        return self.text.text().strip()


class BairrosDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.setWindowIcon(QIcon(str(ICON)))
        self.resize(680, 440)
        self.task = None
        self.mesh_path = None
        self.mesh = FileField('Selecionar malha de setores', 'Malhas de setores (*.gpkg *.shp *.geojson);;Todos (*)')
        self.mesh.text.editingFinished.connect(self.refresh_layers)
        self.layer = QComboBox()
        self.addresses = FileField('Selecionar arquivo de endereços', 'CNEFE (*.csv *.zip);;Todos (*)')
        self.addresses.text.editingFinished.connect(self.suggest_output)
        self.encoding = QComboBox()
        self.encoding.addItem('Automática', 'auto')
        self.encoding.addItem('UTF-8', 'utf-8-sig')
        self.encoding.addItem('Windows-1252', 'cp1252')
        self.output = FileField('Salvar GeoPackage de bairros', 'GeoPackage (*.gpkg)', saving=True)
        self.html = FileField('Salvar relatório HTML', 'Relatório HTML (*.html *.htm)', saving=True)
        self.output.text.editingFinished.connect(self.suggest_report)
        self.report_path = None
        self.progress = QProgressBar()
        self.status = QLabel('Selecione a malha e o CSV de endereços.')
        self.status.setWordWrap(True)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(100)
        self.log.setAccessibleName('Mensagens do processamento')
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText('Fechar')
        buttons.rejected.connect(self.reject)
        self.start = buttons.addButton('Gerar bairros', QDialogButtonBox.ActionRole)
        self.start.setDefault(True)
        self.start.clicked.connect(self.run_task)
        self.cancel = buttons.addButton('Cancelar processamento', QDialogButtonBox.ActionRole)
        self.cancel.setEnabled(False)
        self.cancel.clicked.connect(self.cancel_task)
        help_button = buttons.addButton('Guia do usuário', QDialogButtonBox.HelpRole)
        help_button.clicked.connect(lambda: open_local_file(GUIDE, self))
        self.open_report = buttons.addButton('Abrir relatório', QDialogButtonBox.ActionRole)
        self.open_report.setEnabled(False)
        self.open_report.clicked.connect(lambda: open_local_file(self.report_path, self))

        form = QFormLayout()
        form.addRow('Malha de setores', self.mesh)
        form.addRow('Camada', self.layer)
        form.addRow('CSV ou ZIP do CNEFE', self.addresses)
        form.addRow('Codificação do CSV', self.encoding)
        form.addRow('GeoPackage de saída', self.output)
        form.addRow('Relatório HTML de saída', self.html)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.status)
        layout.addWidget(self.progress)
        layout.addWidget(self.log, 1)
        layout.addWidget(buttons)
        self.inputs = (self.mesh, self.layer, self.addresses, self.encoding, self.output, self.html)

    def refresh_layers(self):
        from osgeo import gdal, ogr
        current = self.mesh.path()
        if current == self.mesh_path and self.layer.count():
            return
        self.mesh_path = current
        self.layer.clear()
        if not current or not Path(current).is_file():
            return
        try:
            dataset = gdal.OpenEx(current, gdal.OF_VECTOR)
            if dataset:
                for index in range(dataset.GetLayerCount()):
                    layer = dataset.GetLayerByIndex(index)
                    if ogr.GT_Flatten(layer.GetGeomType()) in (ogr.wkbPolygon, ogr.wkbMultiPolygon):
                        self.layer.addItem(layer.GetName())
        except RuntimeError as exc:
            self.status.setText(f'Não foi possível abrir a malha: {exc}')
        if not self.layer.count():
            self.status.setText('Nenhuma camada de polígonos de setores foi encontrada.')

    def suggest_output(self):
        if self.addresses.path() and not self.output.path():
            directory = Path(self.addresses.path()).parent
            candidate = directory / 'bairros_cnefe.gpkg'
            index = 2
            while candidate.exists():
                candidate = directory / f'bairros_cnefe_{index}.gpkg'
                index += 1
            self.output.text.setText(str(candidate))
        self.suggest_report()

    def suggest_report(self):
        if self.output.path() and not self.html.path():
            suggested = Path(self.output.path()).with_suffix('.html')
            candidate = suggested
            index = 2
            while candidate.exists():
                candidate = suggested.with_name(f'{suggested.stem}_{index}.html')
                index += 1
            self.html.text.setText(str(candidate))

    def run_task(self):
        self.refresh_layers()
        self.suggest_output()
        if not self.layer.currentText():
            QMessageBox.warning(self, TITLE, 'Selecione uma camada de polígonos de setores.')
            return
        addresses = Path(self.addresses.path())
        if not addresses.is_file() or addresses.suffix.lower() not in ('.csv', '.zip'):
            QMessageBox.warning(self, TITLE, 'Escolha um CSV ou um ZIP com CSV do CNEFE.')
            return
        if not self.output.path():
            QMessageBox.warning(self, TITLE, 'Informe o caminho do GeoPackage de saída.')
            return
        output = Path(self.output.path())
        if output.suffix.lower() != '.gpkg':
            output = output.with_name(output.name + '.gpkg')
            self.output.text.setText(str(output))
        if output.exists() or not output.parent.is_dir():
            QMessageBox.warning(self, TITLE, 'Escolha um arquivo novo em uma pasta que já existe.')
            return
        if not self.html.path():
            QMessageBox.warning(self, TITLE, 'Informe o caminho do relatório HTML.')
            return
        html = Path(self.html.path())
        if html.suffix.lower() not in ('.html', '.htm'):
            html = html.with_name(html.name + '.html')
            self.html.text.setText(str(html))
        if html.exists() or not html.parent.is_dir():
            QMessageBox.warning(self, TITLE, 'Escolha um novo arquivo HTML em uma pasta que já existe.')
            return
        self.log.clear()
        self.progress.setValue(0)
        self.open_report.setEnabled(False)
        self.result_path = output.resolve()
        self.report_path = html.resolve()
        args = (Path(self.mesh.path()).resolve(), self.layer.currentText(), addresses.resolve(),
                self.result_path, self.encoding.currentData(), self.report_path)
        self.task = BairrosTask(args)
        self.task.update.connect(self.update_task)
        self.task.completed.connect(self.finish_task)
        for widget in self.inputs:
            widget.setEnabled(False)
        self.start.setEnabled(False)
        self.cancel.setEnabled(True)
        QgsApplication.taskManager().addTask(self.task)

    def update_task(self, progress, text):
        self.progress.setValue(progress)
        if text:
            self.status.setText(text)
            self.log.appendPlainText(text)

    def cancel_task(self):
        if self.task:
            self.task.cancel()
            self.cancel.setEnabled(False)
            self.status.setText('Cancelando…')

    def finish_task(self, success, cancelled, text):
        self.task = None
        for widget in self.inputs:
            widget.setEnabled(True)
        self.start.setEnabled(True)
        self.cancel.setEnabled(False)
        if not success:
            message = 'Processamento cancelado.' if cancelled else f'Falha no processamento: {text}'
            self.status.setText(message)
            self.log.appendPlainText(message)
            if not cancelled:
                QgsMessageLog.logMessage(message, TITLE, Qgis.Warning)
            return
        self.progress.setValue(100)
        self.status.setText(text)
        self.log.appendPlainText(f'{text}\nGeoPackage: {self.result_path}\nRelatório HTML: {self.report_path}')
        self.open_report.setEnabled(True)
        project = QgsProject.instance()
        for name, label, visible in (
            ('votos_isolados_por_setor', 'Votos isolados por setor', False),
            ('cobertura_municipal', 'Cobertura municipal', False),
            ('setores_classificados', 'Setores classificados', False),
            ('bairros_por_setor', 'Bairros por setor', True),
        ):
            layer = QgsVectorLayer(f'{self.result_path}|layername={name}', label, 'ogr')
            if layer.isValid():
                project.addMapLayer(layer)
                project.layerTreeRoot().findLayer(layer.id()).setItemVisibilityChecked(visible)

    def reject(self):
        if self.task:
            self.cancel_task()
        else:
            super().reject()


class BairrosPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.dialog = None
        self.action = None
        self.help_action = None
        self.pdf_action = None

    def initGui(self):
        self.action = QAction(QIcon(str(ICON)), 'Gerar bairros do CNEFE…', self.iface.mainWindow())
        self.action.setObjectName('GeraBairroGerar')
        self.action.setToolTip('Abrir GeraBairro')
        self.action.triggered.connect(self.open_dialog)
        self.iface.addToolBarIcon(self.action)
        self.help_action = QAction('Guia do usuário', self.iface.mainWindow())
        self.help_action.triggered.connect(lambda: open_local_file(GUIDE, self.iface.mainWindow()))
        self.pdf_action = QAction('Salvar guia em PDF…', self.iface.mainWindow())
        self.pdf_action.triggered.connect(lambda: export_guide_pdf(self.iface.mainWindow()))
        for action in (self.action, self.help_action, self.pdf_action):
            self.iface.addPluginToVectorMenu(TITLE, action)
            self.iface.addPluginToMenu(TITLE, action)

    def open_dialog(self):
        if self.dialog is None:
            self.dialog = BairrosDialog(self.iface.mainWindow())
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def unload(self):
        if self.dialog is not None:
            if self.dialog.task:
                self.dialog.cancel_task()
                self.dialog.task.update.disconnect(self.dialog.update_task)
                self.dialog.task.completed.disconnect(self.dialog.finish_task)
                self.dialog.task = None
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None
        if self.action is not None:
            self.iface.removeToolBarIcon(self.action)
        for action in (self.action, self.help_action, self.pdf_action):
            if action is not None:
                self.iface.removePluginVectorMenu(TITLE, action)
                self.iface.removePluginMenu(TITLE, action)
                action.deleteLater()
        self.action = self.help_action = self.pdf_action = None
