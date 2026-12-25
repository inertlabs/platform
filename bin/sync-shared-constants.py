#!/usr/bin/env python3

"""
Write the platform constants that the frontend, connector and www mirror, so they can't drift.

Reads ``helium/common/enums.py``, ``limits.py`` and ``conf/configs/common.py`` (and, for the field limits, the models)
and writes:

* ``projects/frontend/lib/utils/grade_scale_constants.dart`` — the grade scale templates (``GRADE_SCALE_TEMPLATES``);
  names with words, and "Custom", are read from ``app_en.arb`` keys.
* ``projects/frontend/lib/utils/resource_constants.dart`` — resource status and condition labels
  (``RESOURCE_STATUS_CHOICES``, ``CONDITION_CHOICES``), read from ``app_en.arb`` keys. Fails, writing nothing, until
  ``app_en.arb`` holds each localized label's key with the platform's English text.
* ``projects/frontend/lib/utils/preferred_colors.dart`` — the course color palette (``PREFERRED_COLORS``).
* ``projects/frontend/lib/utils/platform_limits.dart`` — the limits the platform enforces that the app's fields
  mirror (``MAX_OCCURRENCES``, ``RECURRENCE_HORIZON_YEARS``, ``MAX_GRADE_PERCENT``, the cycle length bounds), and
  the model fields' own limits (``max_length``, ``MaxValueValidator``, ``max_digits``). Fails, writing nothing, when
  fields that share one of these limits disagree.
* ``projects/connector/helium_connector/platform_constants.py`` — resource status and condition labels, the ungraded
  sentinels, the recurrence horizon, the cycle length and grade scale band limits, the grade scale preset names and
  ids, and the OAuth scopes.
* ``projects/www/src/platformConstants.ts`` — the limits the site states (the import limits, ``MAX_OCCURRENCES``,
  ``MAX_UPLOAD_SIZE``), and the ``LANGUAGES`` the app is translated into (those with an ``app_<code>.arb``).
"""

import json
import os
import re
import sys
from collections.abc import Callable, Iterable
from decimal import Decimal
from pathlib import Path
from types import ModuleType

_REPO_ROOT = Path(__file__).resolve().parent.parent
_PROJECTS = _REPO_ROOT.parent
_FRONTEND_UTILS = _PROJECTS / "frontend" / "lib" / "utils"
_FRONTEND_GRADE_SCALES = _FRONTEND_UTILS / "grade_scale_constants.dart"
_FRONTEND_RESOURCES = _FRONTEND_UTILS / "resource_constants.dart"
_FRONTEND_COLORS = _FRONTEND_UTILS / "preferred_colors.dart"
_FRONTEND_LIMITS = _FRONTEND_UTILS / "platform_limits.dart"
_FRONTEND_L10N = _PROJECTS / "frontend" / "lib" / "l10n"
_FRONTEND_ARB = _FRONTEND_L10N / "app_en.arb"
_CONNECTOR_CONSTANTS = _PROJECTS / "connector" / "helium_connector" / "platform_constants.py"
_WWW_CONSTANTS = _PROJECTS / "www" / "src" / "platformConstants.ts"

_DART_BANNER = ("// AUTO-GENERATED — DO NOT EDIT.\n"
                "// Written from platform/helium/common/enums.py by:\n"
                "//   platform/bin/sync-shared-constants.py\n")
_DART_LIMITS_BANNER = ("// AUTO-GENERATED — DO NOT EDIT.\n"
                       "// Written from platform/helium/common/limits.py and the platform's models by:\n"
                       "//   platform/bin/sync-shared-constants.py\n")
_PY_BANNER = ("# AUTO-GENERATED — DO NOT EDIT.\n"
              "# Written from platform/helium/common/enums.py and limits.py by:\n"
              "#   platform/bin/sync-shared-constants.py\n")
_TS_BANNER = ("// AUTO-GENERATED — DO NOT EDIT.\n"
              "// Written from platform/helium/common/limits.py and conf/configs/common.py by:\n"
              "//   platform/bin/sync-shared-constants.py\n")


def _dart_string(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'").replace("$", "\\$") + "'"


def _dart_number(value: float) -> str:
    return repr(float(value))


def _labels(choices: tuple[tuple[int, str], ...]) -> dict[int, str]:
    return dict(sorted(choices))


def _arb_key(prefix: str, label: str) -> str:
    return prefix + "".join(word.capitalize() for word in re.findall(r"[A-Za-z0-9]+", label))


def _missing_arb_messages(arb: dict[str, object], prefix: str, labels: dict[int, str]) -> list[str]:
    return [f'  "{_arb_key(prefix, label)}": {json.dumps(label)}'
            for label in labels.values() if arb.get(_arb_key(prefix, label)) != label]


def _dart_localized_map(prefix: str, labels: dict[int, str]) -> str:
    return "\n".join(f"      {value}: l10n.{_arb_key(prefix, label)}," for value, label in labels.items())


def _value_of(labels: dict[int, str], label: str) -> int:
    return next(value for value, candidate in labels.items() if candidate == label)


def _grade_scale_arb_keys(enums: ModuleType) -> dict[int, str]:
    names = {value: name for name, value in vars(enums).items()
             if name.startswith("GRADE_SCALE_") and isinstance(value, int)}
    return {key: _arb_key("gradeScale", names[key].removeprefix("GRADE_SCALE_"))
            for key, template in enums.GRADE_SCALE_TEMPLATES.items() if re.search(r"[A-Za-z]", template["label"])}


def _missing_grade_scale_messages(arb: dict[str, object], enums: ModuleType) -> list[str]:
    keys = _grade_scale_arb_keys(enums)
    expected = [(arb_key, enums.GRADE_SCALE_TEMPLATES[key]["label"]) for key, arb_key in keys.items()]
    expected.append(("gradeScaleCustom", "Custom"))
    return [f'  "{arb_key}": {json.dumps(label)}' for arb_key, label in expected if arb.get(arb_key) != label]


def _render_grade_scales(enums: ModuleType) -> str:
    arb_keys = _grade_scale_arb_keys(enums)
    labels = "\n".join(f"      {key}: l10n.{arb_keys[key]}," if key in arb_keys
                       else f"      {key}: {_dart_string(template['label'])},"
                       for key, template in enums.GRADE_SCALE_TEMPLATES.items())
    scales = []
    for key, template in enums.GRADE_SCALE_TEMPLATES.items():
        bands = "".join(f"\n      GradeScaleBandModel(minGrade: {_dart_number(band['min_grade'])}, "
                        f"gradePoint: {_dart_number(band['grade_point'])}, label: {_dart_string(band['label'])}),"
                        for band in template["scale"])
        scales.append(f"    {key}: [{bands}\n    ]," if bands else f"    {key}: [],")
    return f"""{_DART_BANNER}
import 'package:heliumapp/config/locale_notifier.dart';
import 'package:heliumapp/data/models/planner/grade_scale_band_model.dart';

class GradeScaleTemplate {{
  GradeScaleTemplate._();

  static const int none = {enums.GRADE_SCALE_NONE};

  static const int custom = -1;

  static const Map<int, List<GradeScaleBandModel>> scales = {{
{chr(10).join(scales)}
  }};

  static Map<int, String> get labels {{
    final l10n = LocaleNotifier().localizations;
    return {{
{labels}
    }};
  }}

  static String labelFor(int template) => labels[template] ?? LocaleNotifier().localizations.gradeScaleCustom;
}}
"""


def _render_resources(enums: ModuleType) -> str:
    status = _labels(enums.RESOURCE_STATUS_CHOICES)
    condition = _labels(enums.CONDITION_CHOICES)
    return f"""{_DART_BANNER}
import 'package:heliumapp/config/locale_notifier.dart';
import 'package:heliumapp/data/models/dropdown_item_model.dart';
import 'package:heliumapp/utils/dropdown_extensions.dart';

class ResourceConstants {{
  static const int statusDigital = {_value_of(status, 'Digital')};

  static const int conditionDigital = {_value_of(condition, 'Digital')};

  static Map<int, String> get statusLabels {{
    final l10n = LocaleNotifier().localizations;
    return {{
{_dart_localized_map('resourceStatus', status)}
    }};
  }}

  static List<DropdownItemModel<String>> get statusItems {{
    final items = statusLabels.toDropdownItems();
    return [...items.where((item) => item.id == statusDigital), ...items.where((item) => item.id != statusDigital)];
  }}

  static Map<int, String> get conditionLabels {{
    final l10n = LocaleNotifier().localizations;
    return {{
{_dart_localized_map('resourceCondition', condition)}
    }};
  }}

  static List<DropdownItemModel<String>> get conditionItems => conditionLabels.toDropdownItems();
}}
"""


def _render_colors(enums: ModuleType) -> str:
    colors = "\n".join(f"  Color(0xff{color.lstrip('#').lower()})," for color in enums.PREFERRED_COLORS)
    return f"""{_DART_BANNER}
import 'package:flutter/material.dart';

const List<Color> preferredColors = [
{colors}
];
"""


def _max_length(model, field_name: str) -> int:
    return model._meta.get_field(field_name).max_length


def _max_value(model, field_name: str) -> int | Decimal:
    from django.core.validators import MaxValueValidator

    field = model._meta.get_field(field_name)
    bounds = [validator.limit_value for validator in field.validators if isinstance(validator, MaxValueValidator)]
    if bounds:
        return min(bounds)
    return Decimal(10) ** (field.max_digits - field.decimal_places) - Decimal(10) ** -field.decimal_places


def _shared_limit(name: str, fields: Iterable[tuple[type, str]], read: Callable) -> int | Decimal:
    values = {f"{model.__name__}.{field_name}": read(model, field_name) for model, field_name in fields}
    if len(set(values.values())) != 1:
        sys.exit(f"{name} differs across the fields it mirrors: {values}")
    return next(iter(values.values()))


def _field_limits() -> dict[str, int | Decimal]:
    from helium.auth.models import UserSettings
    from helium.feed.models import ExternalCalendar
    from helium.planner.models import Category, Course, CourseGroup, Event, Homework, Note, Reminder, Resource, \
        ResourceGroup

    return {
        "maxTextLength": _shared_limit("maxTextLength", (
            (CourseGroup, "title"), (Course, "title"), (Course, "room"), (Course, "teacher_name"), (Category, "title"),
            (Homework, "title"), (Event, "title"), (Reminder, "message"), (Note, "title"), (ResourceGroup, "title"),
            (Resource, "title"), (ExternalCalendar, "title")), _max_length),
        "maxCredits": _max_value(Course, "credits"),
        "maxCategoryWeight": _max_value(Category, "weight"),
        "maxReminderOffset": _shared_limit("maxReminderOffset", (
            (Reminder, "offset"), (UserSettings, "default_reminder_offset")), _max_value),
        "maxAtRiskThreshold": _max_value(UserSettings, "at_risk_threshold"),
        "maxOnTrackTolerance": _max_value(UserSettings, "on_track_tolerance"),
        "maxPriorCredits": _max_value(UserSettings, "prior_credits"),
        "maxPriorGpa": _max_value(UserSettings, "prior_gpa"),
    }


def _dart_limit(name: str, value: int | Decimal) -> str:
    if isinstance(value, Decimal):
        return f"  static const double {name} = {_dart_number(value)};\n"
    return f"  static const int {name} = {value};\n"


def _render_limits(limits: ModuleType, field_limits: dict[str, int | Decimal]) -> str:
    values = {
        "maxOccurrences": limits.MAX_OCCURRENCES,
        "recurrenceHorizonYears": limits.RECURRENCE_HORIZON_YEARS,
        "maxGradePercent": limits.MAX_GRADE_PERCENT,
        "minCycleLength": limits.MIN_CYCLE_LENGTH,
        "maxCycleLength": limits.MAX_CYCLE_LENGTH,
        **field_limits,
    }
    return (f"{_DART_LIMITS_BANNER}\nclass PlatformLimits {{\n  PlatformLimits._();\n\n"
            + "\n".join(_dart_limit(name, value) for name, value in values.items()) + "}\n")


def _render_connector(enums: ModuleType, limits: ModuleType) -> str:
    def as_tuple(labels: Iterable[str]) -> str:
        return "(\n" + "".join(f'    "{label}",\n' for label in labels) + ")"

    def as_dict(labels: dict[int, str]) -> str:
        return "{\n" + "".join(f'    {value}: "{label}",\n' for value, label in labels.items()) + "}"

    presets = {key: template['label'] for key, template in enums.GRADE_SCALE_TEMPLATES.items()
               if key != enums.GRADE_SCALE_NONE}
    resource_status_names = "".join(f'    "{label}",\n' for label in _labels(enums.RESOURCE_STATUS_CHOICES).values())
    grade_scale_preset_names = "".join(f'    "{label}",\n' for label in presets.values())
    grade_scale_presets = "".join(f'    "{label}": {key},\n' for key, label in presets.items())

    return f"""{_PY_BANNER}
from typing import Final, Literal

RESOURCE_STATUSES: Final[dict[int, str]] = {as_dict(_labels(enums.RESOURCE_STATUS_CHOICES))}
RESOURCE_CONDITIONS: Final[dict[int, str]] = {as_dict(_labels(enums.CONDITION_CHOICES))}
ResourceStatus = Literal[
{resource_status_names}]
UNGRADED: Final = "{enums.UNGRADED}"
NO_GRADE: Final = {enums.NO_GRADE}
RECURRENCE_HORIZON_YEARS: Final = {limits.RECURRENCE_HORIZON_YEARS}
MIN_CYCLE_LENGTH: Final = {limits.MIN_CYCLE_LENGTH}
MAX_CYCLE_LENGTH: Final = {limits.MAX_CYCLE_LENGTH}
MIN_GRADE_SCALE_BANDS: Final = {limits.MIN_GRADE_SCALE_BANDS}
MAX_GRADE_SCALE_BANDS: Final = {limits.MAX_GRADE_SCALE_BANDS}
GradeScalePreset = Literal[
{grade_scale_preset_names}]
GRADE_SCALE_PRESETS: Final[dict[GradeScalePreset, int]] = {{
{grade_scale_presets}}}
OAUTH_SCOPES: Final = {as_tuple(scope for scope, _ in enums.OAUTH_SCOPE_CHOICES)}
"""


def _render_www(limits: ModuleType, max_upload_size: int, languages: list[tuple[str, str]]) -> str:
    values = {
        "MAX_IMPORT_ASSIGNMENTS": limits.MAX_IMPORT_HOMEWORK,
        "MAX_IMPORT_EVENTS": limits.MAX_IMPORT_EVENTS,
        "MAX_OCCURRENCES": limits.MAX_OCCURRENCES,
        "MAX_UPLOAD_BYTES": max_upload_size,
    }
    app_languages = ", ".join(f"'{name}'" for code, name in languages
                              if (_FRONTEND_L10N / f"app_{code}.arb").exists())
    return (_TS_BANNER + "\n" + "".join(f"export const {name} = {value};\n" for name, value in values.items())
            + f"export const LANGUAGES = [{app_languages}];\n")


def main() -> None:
    sys.path.insert(0, str(_REPO_ROOT))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "conf.settings")
    import django

    django.setup()
    from django.conf import settings
    from helium.common import enums, limits

    arb = json.loads(_FRONTEND_ARB.read_text(encoding="utf-8"))
    missing = (_missing_grade_scale_messages(arb, enums)
               + _missing_arb_messages(arb, "resourceStatus", _labels(enums.RESOURCE_STATUS_CHOICES))
               + _missing_arb_messages(arb, "resourceCondition", _labels(enums.CONDITION_CHOICES)))
    if missing:
        sys.exit(f"Add these messages, with a description, to {_FRONTEND_ARB.relative_to(_PROJECTS)}, "
                 "then run again:\n" + "\n".join(missing))

    for path, content in ((_FRONTEND_GRADE_SCALES, _render_grade_scales(enums)),
                          (_FRONTEND_RESOURCES, _render_resources(enums)),
                          (_FRONTEND_COLORS, _render_colors(enums)),
                          (_FRONTEND_LIMITS, _render_limits(limits, _field_limits())),
                          (_CONNECTOR_CONSTANTS, _render_connector(enums, limits)),
                          (_WWW_CONSTANTS, _render_www(limits, settings.MAX_UPLOAD_SIZE, settings.LANGUAGES))):
        path.write_text(content, encoding="utf-8")
        print(f"Wrote {path.relative_to(_PROJECTS)}")


if __name__ == "__main__":
    main()
