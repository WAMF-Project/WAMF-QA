"""Derive proposals from the captured baseline without resolving dependencies."""
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parent / 'manifests'
VARIANTS = {
    'candidate-a-py312-numpy2': {'numpy': '2.5.5'},
    'candidate-b-py313-numpy2': {'numpy': '2.5.5'},
    'candidate-c-py314-numpy2': {'numpy': '2.5.5', 'PyYAML': '6.0.4'},
}


def pins(text):
    return dict(line.split('==') for line in text.splitlines() if '==' in line and not line.startswith('#'))


def main():
    baseline = (DIRECTORY / 'baseline-py312.txt').read_text()
    development = (DIRECTORY / 'baseline-py312-dev.txt').read_text().splitlines()[1:]
    for name, changes in VARIANTS.items():
        text = baseline
        for package, version in changes.items():
            text = text.replace(f'{package}=={pins(baseline)[package]}', f'{package}=={version}')
        expected = pins(baseline) | changes
        assert pins(text) == expected and len(expected) == 38
        header = '# PROPOSED ONLY: not installed or validated.\n# Historical comments below describe the captured DEV baseline, not this proposal.\n'
        (DIRECTORY / (name + '.txt')).write_text(header + text)
        (DIRECTORY / (name + '-dev.txt')).write_text('-r ' + name + '.txt\n' + '\n'.join(development) + '\n')
    print('Three production/development proposals reproduced; only approved pin differences.')


if __name__ == '__main__':
    main()
