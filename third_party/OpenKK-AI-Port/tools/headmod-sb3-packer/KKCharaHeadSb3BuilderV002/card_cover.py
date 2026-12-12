"""Build the outer card PNG from the embedded, undecorated student portrait."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from head_builder import require, keys, path


def validate(config, base, check_files=True):
    keys(config, ['mode', 'portraitPath'], [], 'cardCover')
    config.setdefault('mode', 'student-id')
    require(config['mode'] in ('student-id', 'preserve'), 'Unknown cardCover mode')
    if 'portraitPath' in config:
        require(config['mode'] == 'student-id', 'portraitPath requires student-id mode')
        config['portraitPath'] = path(config['portraitPath'], base)
        if check_files:
            require(Path(config['portraitPath']).is_file(), 'Card portrait missing')
    return config


def prepare(card, config):
    if config.get('mode', 'student-id') == 'preserve':
        return card.image, dict(mode='preserve', changed=False)
    external = config.get('portraitPath')
    portrait = Path(external).read_bytes() if external else card.face_image
    require(portrait and portrait.startswith(b'\x89PNG\r\n\x1a\n'),
            'Missing PNG student portrait; supply cardCover.portraitPath or explicitly use preserve mode')
    # Windows System.Drawing renders the existing portrait and a deterministic label;
    # the embedded raw portrait is never modified or reused from a watermarked cover.
    powershell = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    with tempfile.TemporaryDirectory(prefix='kk-card-cover-') as tmp:
        source = Path(tmp) / 'portrait.png'; dest = Path(tmp) / 'cover.png'
        source.write_bytes(portrait)
        result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-File',
                                 str(Path(__file__).with_name('render_card_cover.ps1')),
                                 '-SourcePath', str(source), '-DestinationPath', str(dest)],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        require(result.returncode == 0 and dest.is_file(), 'Student cover failed: ' + result.stderr.strip())
        report = json.loads(result.stdout)
        payload = dest.read_bytes()
    report.update(mode='student-id', source=external or 'card.face_image', changed=payload != card.image,
                  embeddedPortraitChanged=False, newlyRenderedCharacter=False)
    return payload, report
