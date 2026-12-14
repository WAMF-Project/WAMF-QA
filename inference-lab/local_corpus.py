"""Offline local-video frame extraction. All media and provenance stay ignored."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import re

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / '.runtime-lab'
DIRECTORY = LOCAL / 'corpus-s3d2a2'


def scout(dense=False):
    from PIL import Image, ImageDraw
    DIRECTORY.mkdir(exist_ok=True)
    sources = sorted(Path('/home/ian/frigate-test-videos').glob('*.mp4'))
    integrity = json.loads((LOCAL / 'evidence/s3d2a2/integrity-before.json').read_text())
    records = []
    times = list(range(0, 1201, 60)) if dense else [30, 120, 300, 600, 900]
    if dense:
        sources = sources[:2]
    for number, source in enumerate(sources, 1):
        for timestamp in times:
            identity = f'source{number:02d}-t{timestamp:04d}'
            output = DIRECTORY / (identity + '.png')
            command = ['ffmpeg', '-nostdin', '-v', 'error', '-hwaccel', 'none', '-ss', str(timestamp),
                       '-i', str(source), '-frames:v', '1', '-threads', '1', '-update', '1', str(output)]
            if not output.exists():
                subprocess.run(command, capture_output=True, check=True, timeout=30)
            records.append(dict(id=identity, source=str(source), source_sha256=integrity['media'][str(source)],
                                requested_timestamp_seconds=timestamp, extraction=command,
                                frame_sha256=hashlib.sha256(output.read_bytes()).hexdigest(), file=str(output)))
    columns = 6 if dense else 5
    rows = (len(records) + columns - 1) // columns
    board = Image.new('RGB', (columns * 320, rows * 205), 'white')
    draw = ImageDraw.Draw(board)
    for index, record in enumerate(records):
        with Image.open(record['file']) as image:
            image.thumbnail((320, 180))
            x, y = index % columns * 320, index // columns * 205
            board.paste(image, (x, y))
            draw.text((x + 4, y + 182), record['id'], fill='black')
    suffix = '-dense' if dense else ''
    board.save(DIRECTORY / f'scout{suffix}.jpg')
    (DIRECTORY / f'scout{suffix}-private.json').write_text(json.dumps(records, indent=2) + '\n')
    print('Extracted', len(records), 'offline frames; private contact sheet ready.')


def build():
    from PIL import Image
    import shutil
    records = []
    for suffix in ['', '-dense']:
        records.extend(json.loads((DIRECTORY / f'scout{suffix}-private.json').read_text()))
    lookup = {r['id']: r for r in records}
    selections = [
        ('blue-tit', 'Cyanistes caeruleus', 'source01-t0240', [470, 150, 650, 340]),
        ('great-tit', 'Parus major', 'source01-t0300', [150, 160, 460, 350]),
        ('robin', 'Erithacus rubecula', 'source02-t0420', [340, 120, 550, 310]),
        ('magpie', 'Pica pica', 'source03-t0120', [160, 0, 380, 175]),
        ('empty-feeder', None, 'source01-t0000', None),
    ]
    corpus = []
    for name, species, identity, box in selections:
        record = lookup[identity]
        frame = Path(record['file'])
        assert hashlib.sha256(frame.read_bytes()).hexdigest() == record['frame_sha256']
        for variant in ['full', 'crop'] if box else ['full']:
            output = DIRECTORY / (name + '-' + variant + '.png')
            if variant == 'full':
                shutil.copyfile(frame, output)
            else:
                with Image.open(frame) as image, image.crop(box) as cropped:
                    cropped.save(output, format='PNG')
            corpus.append(dict(id=output.stem, file=str(output.relative_to(ROOT)),
                               sha256=hashlib.sha256(output.read_bytes()).hexdigest(),
                               visual_annotation=species or 'empty feeder', annotation_method='manual visual inspection; not an expert-labelled accuracy dataset',
                               source_id=identity.split('-')[0], source_sha256=record['source_sha256'],
                               requested_timestamp_seconds=record['requested_timestamp_seconds'],
                               full_frame_sha256=record['frame_sha256'], crop_xyxy=box if variant == 'crop' else None,
                               extraction='FFmpeg 6.1.1: CPU decode, accurate input seek, first frame, PNG, one output thread; crop with Pillow 13.0.0'))
    target = ROOT / 'inference-lab/corpus-s3d2a2.json'
    assert not target.exists(), 'Preserve the selected corpus manifest'
    target.write_text(json.dumps(dict(schema=1, redistribution_rights='unverified: generated images stay Git-ignored', fixtures=corpus), indent=2) + '\n')
    print('Selected', len(corpus), 'frames/crops with visual annotations; images remain ignored.')


def timestamps():
    manifest = ROOT / 'inference-lab/corpus-s3d2a2.json'
    corpus = json.loads(manifest.read_text())
    records = []
    for suffix in ['', '-dense']:
        records.extend(json.loads((DIRECTORY / f'scout{suffix}-private.json').read_text()))
    lookup = {r['id']: r for r in records}
    seen = {}
    for fixture in corpus['fixtures']:
        key = f"{fixture['source_id']}-t{fixture['requested_timestamp_seconds']:04d}"
        if key not in seen:
            record = lookup[key]
            output = DIRECTORY / (key + '-pts-verified.png')
            command = ['ffmpeg', '-nostdin', '-v', 'info', '-hwaccel', 'none', '-copyts',
                       '-ss', str(record['requested_timestamp_seconds']), '-i', record['source'],
                       '-vf', 'showinfo', '-frames:v', '1', '-threads', '1', '-update', '1', str(output)]
            completed = subprocess.run(command, capture_output=True, text=True, check=True, timeout=30)
            (DIRECTORY / (key + '-showinfo.log')).write_text(completed.stderr)
            assert hashlib.sha256(output.read_bytes()).hexdigest() == record['frame_sha256']
            matches = re.findall(r'n:\s*0\s+pts:\s*\d+\s+pts_time:([0-9.]+)', completed.stderr)
            assert len(matches) == 1
            seen[key] = float(matches[0])
        fixture['actual_first_frame_pts_seconds'] = seen[key]
        fixture['pts_verification'] = 'FFmpeg copyts/showinfo n=0; output PNG SHA-256 equals original extraction'
    manifest.write_text(json.dumps(corpus, indent=2) + '\n')
    print('Verified original PTS and identical PNG bytes:', seen)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['scout', 'build', 'timestamps'])
    parser.add_argument('--dense', action='store_true')
    args = parser.parse_args()
    if args.action == 'scout':
        scout(args.dense)
    elif args.action == 'build':
        build()
    else:
        timestamps()
