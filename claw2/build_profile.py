"""Small ESP-IDF build profile; preserve custom component definitions."""
import re
from pathlib import Path

LEGACY_PROJECT = 'cmake_minimum_required(VERSION 3.16)\ninclude($ENV{IDF_PATH}/tools/cmake/project.cmake)\nproject(claw2_firmware)\n'
MINIMAL_PROJECT = LEGACY_PROJECT.replace('project(claw2_firmware)', 'idf_build_set_property(MINIMAL_BUILD ON)\nproject(claw2_firmware)')
DEFAULT_MAIN = 'idf_component_register(SRCS "main.c" INCLUDE_DIRS ".")\n'


def bootstrap_requirements(project, idf_root):
    """Upgrade only our untouched scaffold, using installed official headers.

    Custom CMake is maintained by the firmware agent via PRIV_REQUIRES. Never
    replace its sources, include paths or component dependencies.
    """
    cmake = project / 'main/CMakeLists.txt'
    if not cmake.exists() or cmake.read_text('utf-8').strip() != DEFAULT_MAIN.strip():
        return None
    components = Path(idf_root) / 'components'
    requirements = set()
    for source in (project / 'main').rglob('*'):
        if source.is_file() and source.suffix.lower() in {'.c', '.h', '.cpp', '.hpp'}:
            if source.resolve() != source:
                raise ValueError('源码不允许链接')
            for header in re.findall(r'^\s*#\s*include\s*[<"]([\w/.-]+)[>"]', source.read_text('utf-8'), re.M):
                if '..' in Path(header).parts:
                    continue
                matches = set()
                for pattern in ('*/include/', '*/*/include/'):
                    for path in components.glob(pattern + header):
                        matches.add(path.relative_to(components).parts[0])
                if len(matches) == 1:
                    requirements.update(matches)
    if not requirements:
        return None
    return DEFAULT_MAIN.replace(')', ' PRIV_REQUIRES ' + ' '.join(sorted(requirements)) + ')')
