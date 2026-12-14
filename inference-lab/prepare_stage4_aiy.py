"""Verify and privately copy the existing local AIY artifact; no downloads."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path('/home/ian/WAMF-DEV/data/models/bird/aiy-v1/bird-aiy-v1.tflite')
DESTINATION = ROOT / '.runtime-lab/evidence/s3d2a4/models/bird-aiy-v1.tflite'
REPORT = ROOT / 'runtime-lab/reports/s3d2a4-aiy-identity.json'
MODEL_HASH = '1dea79841cd7d767515c928ed5010ec49df57bef37aaa894f70b44eaa45d1cab'
LABELS = {'probability-labels-en.txt': '9931977128c4df7b8f01741509d907f0792bb8687eae1b5eca5068dafe5f3df2',
          'probability-labels.txt': '24b64c5ed5cff98055d06e9705012c53c232a4aaf2e5cef821ac62282fac012d'}


def main():
    assert not DESTINATION.exists() and not REPORT.exists(), 'Preserve existing model/evidence'
    content = SOURCE.read_bytes()
    assert hashlib.sha256(content).hexdigest() == MODEL_HASH and len(content) == 3621418
    # Constants are pinned to the read-only release catalogue/packaging source.
    catalogue = Path('/home/ian/WAMF-DEV/models/catalog.yml').read_text()
    assert MODEL_HASH in catalogue and 'size_bytes: 3621418' in catalogue
    DESTINATION.parent.mkdir(exist_ok=False)
    DESTINATION.write_bytes(content)
    labels = {}
    with zipfile.ZipFile(SOURCE) as archive:
        for name, expected in LABELS.items():
            data = archive.read(name)
            assert hashlib.sha256(data).hexdigest() == expected
            labels[name] = dict(sha256=expected, count=len(data.decode().splitlines()))
        ancillary = {name: hashlib.sha256(archive.read(name)).hexdigest() for name in ['LICENSE', 'NOTICE', 'inat_bird_labels.txt']}
    report = dict(available=True, catalog_sha256=MODEL_HASH, size_bytes=len(content), labels=labels,
                  associated_hashes=ancillary, local_copy_sha256=MODEL_HASH,
                  source='Existing DEV managed model artifact; read-only; copied into private QA evidence; no download')
    REPORT.write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
