"""Build a local, isolated AnyLogic export from the workshop's reference model."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path


INSTALLATION = Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'AnyLogic 8.9 Professional'
EXPORT_NAME = 'Excel_Test_Konveyor_Simulation'
DESKTOP_EXPORT = 'runtime-giyotin-display'
WORKBOOK = 'AnyLogic_Test_Plani.xlsx'


def add_packing_station(model):
    variables = [
        ('mes_packing_queue', 'java.util.ArrayDeque<String[]>', 'new java.util.ArrayDeque<>()'),
        ('mes_packing_seconds', 'double', 'Double.parseDouble(System.getProperty("mes.anylogic.packingSeconds", "6"))'),
        ('mes_packing_due', 'double', '0'),
        ('mes_packed', 'int', '0'),
        ('mes_packing_peak', 'int', '0'),
    ]
    definitions = ''.join(
        f'<Variable Class="PlainVariable"><Id>{1792331000000 + index}</Id><Name>{name}</Name>'
        '<X>1080</X><Y>800</Y><Label><X>10</X><Y>0</Y></Label>'
        '<PublicFlag>false</PublicFlag><PresentationFlag>false</PresentationFlag><ShowLabel>false</ShowLabel>'
        '<Properties SaveInSnapshot="false" Constant="false" AccessType="public" StaticVariable="false">'
        f'<Type><![CDATA[{kind}]]></Type><InitialValue Class="CodeValue"><Code><![CDATA[{initial}]]></Code>'
        '</InitialValue></Properties></Variable>\n'
        for index, (name, kind, initial) in enumerate(variables)
    )
    model = model.replace('<Variables>', '<Variables>\n' + definitions, 1)
    destination = 'test_durum = "Depolanan: " + test_tamamlanan + " / " + test_kimlikler.size();'
    completion = '    if (!surekli_akis && !test_rapor_yazildi && test_tamamlanan == test_kimlikler.size()) {'
    dispatch = 'if (akis_sevk_zamani.containsKey(renk) && time() >= akis_sevk_zamani.get(renk)) {'
    counters = r'        b.append(",\"shipped\":").append(akis_sevk_edilen)'
    updates = {
        destination: destination + '''
if (mes_packing_queue.isEmpty()) mes_packing_due = time() + mes_packing_seconds;
mes_packing_queue.add(new String[]{kutu.test_kutu_id, kutu.kutu_rengi});
mes_packing_peak = Math.max(mes_packing_peak, mes_packing_queue.size());
test_kayit.accept("PAKET_KUYRUK;" + kutu.test_kutu_id + ";" + kutu.kutu_rengi + ";" + mes_packing_queue.size());''',
        completion: '''    while (!mes_packing_queue.isEmpty() && time() >= mes_packing_due) {
        String[] packed = mes_packing_queue.remove();
        mes_packed++;
        test_kayit.accept("PAKETLENDI;" + packed[0] + ";" + packed[1] + ";" + mes_packing_seconds);
        mes_packing_due += mes_packing_seconds;
    }
    if (!surekli_akis && !test_rapor_yazildi && test_tamamlanan == test_kimlikler.size() && mes_packed == test_kimlikler.size()) {''',
        dispatch: '''if (akis_sevk_zamani.containsKey(renk) && time() >= akis_sevk_zamani.get(renk)
                && mes_packing_queue.stream().noneMatch(row -> row[1].equals(renk))) {''',
        counters: r'''        b.append(",\"packed\":").append(mes_packed).append(",\"packingQueue\":").append(mes_packing_queue.size());
        b.append(",\"packingQueuePeak\":").append(mes_packing_peak).append(",\"packingSeconds\":").append(mes_packing_seconds);
''' + counters,
    }
    for anchor, replacement in updates.items():
        if model.count(anchor) != 1:
            raise ValueError(f'Paketleme ekleme noktası doğrulanamadı: {anchor}')
        model = model.replace(anchor, replacement, 1)
    return model


def add_giyotin_display(model):
    shapes = (
        ('mes_giyotin_label', 'GİYOTİN', 30, 116, 15, 0x1F2937),
        ('mes_giyotin_left', '●', 120, 108, 24, 0xDC2626),
        ('mes_giyotin_right', '●', 157, 108, 24, 0xDC2626),
        ('mes_giyotin_status', 'Kesim yok', 207, 116, 15, 0x1F2937),
    )
    presentation = ''.join(
        f'<Text><Id>{1792331100000 + index}</Id><Name><![CDATA[{name}]]></Name>'
        f'<X>{x}</X><Y>{y}</Y><Label><X>10</X><Y>0</Y></Label>'
        '<PublicFlag>true</PublicFlag><PresentationFlag>true</PresentationFlag><ShowLabel>false</ShowLabel>'
        '<DrawMode>SHAPE_DRAW_2D3D</DrawMode><EmbeddedIcon>false</EmbeddedIcon><Z>0</Z><Rotation>0.0</Rotation>'
        f'<Color>{color - 0x1000000}</Color><Text><![CDATA[{label}]]></Text>'
        f'<Font><Name>SansSerif</Name><Size>{size}</Size><Style>1</Style></Font><Alignment>LEFT</Alignment></Text>\n'
        for index, (name, label, x, y, size, color) in enumerate(shapes)
    )
    before_summary = re.compile(r'<Text>\s*<Id>1792330000034</Id>')
    model, matches = before_summary.subn(lambda match: presentation + match.group(), model)
    if matches != 1:
        raise ValueError('AnyLogic Giyotin gösterge konumu doğrulanamadı.')

    tick = '    live_last_write=System.currentTimeMillis();'
    controls = '''
    boolean giyotinActive = bant_kesme.delaySize() > 0;
    java.awt.Color giyotinColor = new java.awt.Color(giyotinActive ? 0x16A34A : 0xDC2626);
    mes_giyotin_left.setColor(giyotinColor);
    mes_giyotin_right.setColor(giyotinColor);
    mes_giyotin_status.setText(giyotinActive ? "Çevrim sürüyor" : "Kesim yok");'''
    products = r'        b.append(",\"products\":[");'
    state = r'        b.append(",\"giyotin\":{\"active\":").append(giyotinActive).append("}");'
    if model.count(tick) != 1 or model.count(products) != 1:
        raise ValueError('AnyLogic Giyotin kare çıktısı doğrulanamadı.')
    return model.replace(tick, tick + controls, 1).replace(products, state + '\n' + products, 1)


def isolate_paths(model, defaults=None):
    paths = {
        WORKBOOK: 'new java.io.File(System.getProperty("mes.anylogic.modelDir"), "AnyLogic_Test_Plani.xlsx").getPath()',
        'senaryo.txt': 'new java.io.File(System.getProperty("mes.anylogic.runDir"), "senaryo.txt").getPath()',
        'uretim_modu.txt': 'new java.io.File(System.getProperty("mes.anylogic.runDir"), "uretim_modu.txt").getPath()',
        'model': 'System.getProperty("mes.anylogic.runDir")',
    }
    for name, expression in paths.items():
        pattern = rf'<Code><!\[CDATA\["[A-Za-z]:/[^"\r\n]*/{re.escape(name)}"\]\]></Code>'
        model, count = re.subn(pattern, lambda _: f'<Code><![CDATA[{expression}]]></Code>', model)
        if count != 1:
            raise ValueError(f'Model yolu doğrulanamadı: {name}')
    if re.search(r'["\x27][A-Za-z]:[/\\]', model):
        raise ValueError('Modelde doğrulanmamış sabit dosya yolu var.')
    if defaults:
        shared, workbook_dir = defaults
        for setting, path in (('modelDir', workbook_dir), ('runDir', shared / 'desktop')):
            expression = f'System.getProperty("mes.anylogic.{setting}")'
            # The desktop copy supplies local defaults. The exported process overrides them.
            model = model.replace(expression, f'{expression[:-1]}, {json.dumps(path.as_posix(), ensure_ascii=False)})')
        worker = (Path(__file__).with_name('anylogic_assets') / 'desktop-mqtt.java.txt').read_text(encoding='utf-8')
        worker = worker.replace('@CONTROL_DIRECTORY@', json.dumps(shared.as_posix(), ensure_ascii=False))
        anchor = '    if (!test_yuklendi) {\n'
        if model.count(anchor) != 1:
            raise ValueError('Masaüstü AnyLogic başlangıç olayı doğrulanamadı.')
        model = model.replace(anchor, anchor + worker.rstrip() + '\n', 1)
        products = r'        b.append(",\"products\":[");'
        counts = r'''        b.append(",\"stationOutputs\":{\"cutting\":").append(bant_kesme.out.count())
            .append(",\"coating\":").append(kutu_kaplama.out.count()).append("}");'''
        if model.count(products) != 1:
            raise ValueError('AnyLogic kare çıktısı doğrulanamadı.')
        model = model.replace(products, counts + '\n' + products, 1)
    return model


def portable_desktop_paths(model, shared, model_dir):
    for setting, default, directory in (
        ('modelDir', '.', model_dir),
        ('desktopDir', '.', shared / 'desktop'),
        ('sharedDir', '.anylogic', shared),
    ):
        anchor = f'"mes.anylogic.{setting}", "{default}"'
        if anchor not in model:
            raise ValueError(f'Taşınabilir modelde yol ayarı bulunamadı: {setting}')
        model = model.replace(anchor, f'"mes.anylogic.{setting}", {json.dumps(directory.as_posix(), ensure_ascii=False)}')
    return model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path, help='Bundled or legacy Excel_Test_Konveyor.alp')
    parser.add_argument('--installation', type=Path, default=INSTALLATION)
    parser.add_argument('--desktop', '--mqtt', dest='desktop', action='store_true',
                        help='Prepare a desktop model and an export that share the MES session')
    parser.add_argument('--output', type=Path, help='Standalone export folder under .local')
    args = parser.parse_args()
    source = args.model.resolve(strict=True)
    project = Path(__file__).resolve().parent.parent
    local = (project / '.local').resolve()
    if not local.is_relative_to(project):
        raise ValueError('Yerel model klasörü proje kökünün içinde olmalı.')
    shared = local / 'anylogic-mqtt'
    if args.desktop and args.output:
        parser.error('--output is for standalone exports')
    output = args.output.resolve() if args.output else shared / DESKTOP_EXPORT if args.desktop else local / 'anylogic-box-flow'
    if not output.is_relative_to(local) or output == local:
        raise ValueError('Yerel çıktı klasörü .local içinde olmalı.')
    if output.exists():
        raise FileExistsError(f'Yerel çıktı klasörü kullanımda: {output}')
    install = args.installation.resolve(strict=True)
    java = install / 'jre' / 'bin' / 'java.exe'
    javac = java.with_name('javac.exe')
    cli = install / 'AnyLogic.exe'
    for path in (java, javac, cli, source.with_name(WORKBOOK)):
        if not path.is_file():
            raise FileNotFoundError(path)
    model_dir = output / 'model'
    if args.desktop:
        desktop = shared / 'desktop'
        desktop.mkdir(parents=True, exist_ok=True)
        for name, value in (('senaryo.txt', 'T07'), ('uretim_modu.txt', 'SUREKLI')):
            path = desktop / name
            if not path.exists():
                path.write_text(value, encoding='utf-8')
    model = source.read_text(encoding='utf-8-sig')
    if '<!-- AT-ZEZE portable desktop model -->' in model:
        if args.desktop:
            model = portable_desktop_paths(model, shared, model_dir)
    else:
        model = isolate_paths(model, (shared, model_dir) if args.desktop else None)
        model = add_giyotin_display(add_packing_station(model))
    model_dir.mkdir(parents=True)
    copy = model_dir / 'Excel_Test_Konveyor.alp'
    copy.write_text(model, encoding='utf-8', newline='\n')
    shutil.copyfile(source.with_name(WORKBOOK), model_dir / WORKBOOK)
    export = output / 'export'
    build_workspace = output / 'build-workspace'
    build_workspace.mkdir()
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    subprocess.run([str(cli), '-data', str(build_workspace), '-e', '-o', str(export), f'{copy}:Simulation'], cwd=output, check=True,
                   timeout=300, creationflags=flags)
    runtime = export / EXPORT_NAME
    if not (runtime / 'model.jar').is_file():
        raise FileNotFoundError(runtime / 'model.jar')
    classpath = os.pathsep.join(str(path) for path in (runtime / 'model.jar', runtime / 'lib' / '*'))
    subprocess.run([str(javac), '-encoding', 'UTF-8', '-cp', classpath, '-d', str(output),
                    str(Path(__file__).with_name('anylogic_assets') / 'MesEngineBridge.java')],
                   cwd=output, check=True, timeout=60, creationflags=flags)
    manifest = {'schema': 1, 'java': str(java), 'model_sha256': hashlib.sha256(copy.read_bytes()).hexdigest(), 'packing': True}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(f'AnyLogic export ready: {output}')


if __name__ == '__main__':
    main()
