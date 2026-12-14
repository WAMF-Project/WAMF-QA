"""Emit a sanitized interpreter/dependency inventory; never import WAMF."""
import importlib
import importlib.metadata as metadata
import json
import platform
import sys
import sysconfig


def main():
    native = ['numpy', 'PIL.Image', 'yaml._yaml', 'aiohttp._http_parser',
              'cffi', '_cffi_backend', 'pycares', 'markupsafe._speedups',
              'ml_dtypes._ml_dtypes_ext', 'google._upb._message',
              'frozenlist._frozenlist', 'multidict._multidict',
              'propcache._helpers_c', 'yarl._quoting_c', 'charset_normalizer.md',
              'ai_edge_litert.interpreter']
    results = {}
    for name in native:
        try:
            importlib.import_module(name)
            results[name] = 'passed'
        except Exception as error:
            results[name] = type(error).__name__
    result = dict(python=sys.version, build=platform.python_build(), compiler=platform.python_compiler(),
                  machine=platform.machine(), libc=platform.libc_ver(), cache_tag=sys.implementation.cache_tag,
                  gil_disabled=bool(sysconfig.get_config_var('Py_GIL_DISABLED')),
                  installed={d.metadata['Name']: d.version for d in sorted(metadata.distributions(),
                             key=lambda d: d.metadata['Name'].lower())}, native_imports=results,
                  wamf_modules_imported=[n for n in sys.modules if n in ('speciesid', 'webui') or n.startswith('app.')])
    print(json.dumps(result, indent=2))
    assert all(v == 'passed' for v in results.values())
    assert not result['wamf_modules_imported']


if __name__ == '__main__':
    main()
