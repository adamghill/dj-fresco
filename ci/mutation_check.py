"""Mutation checks: reintroduce known-bad variants of the fast paths and confirm
the test suite catches each one.

    .venv/bin/python ci/mutation_check.py            # all mutations
    .venv/bin/python ci/mutation_check.py M3 M7      # some

Each mutation is a (file, old, new) text replacement applied to the source,
then `pytest tests/unit -x -q` (or a narrower selection) runs; a mutation is
"killed" if pytest fails. The file is always restored. Exit 1 if any survive.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "dj_fresco"

MUTATIONS = {
    # --- widgets -----------------------------------------------------------------
    "M1 widget text not escaped": (
        "widgets.py",
        "    if t is str:\n        return _escape(v)\n    if t is SafeString:\n        return str.__str__(v)\n    return None",
        "    if t is str:\n        return v\n    if t is SafeString:\n        return str.__str__(v)\n    return None",
        "tests/unit/test_widgets.py",
    ),
    "M2 attrs['items'] not detected": (
        "widgets.py",
        'if type(attrs) is not dict or "items" in attrs:',
        "if type(attrs) is not dict:",
        "tests/unit/test_widgets.py",
    ),
    "M3 engine options not checked": (
        "widgets.py",
        "def _engine_ok(engine):\n",
        "def _engine_ok(engine):\n    return True\n",
        "tests/unit/test_widgets.py",
    ),
    "M4 included templates not verified": (
        "widgets.py",
        "        if t.source != _EXPECTED[sub]:\n            return False",
        "        pass",
        "tests/unit/test_widgets.py",
    ),
    "M5 extra context keys allowed": (
        "widgets.py",
        "    if keys is None or context.keys() != keys:",
        "    if keys is None:",
        "tests/unit/test_widgets.py",
    ),
    "M6 lazy attr values not escaped": (
        "widgets.py",
        "    if t is str:\n        return _escape(r)",
        "    if t is str:\n        return r",
        "tests/unit/test_widgets.py tests/unit/test_fuzz_widgets.py",
    ),
    "M7 test instrumentation ignored": (
        "widgets.py",
        "    if tr is not _STOCK_TEMPLATE__RENDER and not (",
        "    if False and not (",
        "tests/unit/test_widgets.py",
    ),
    "M8 False attrs rendered": (
        "widgets.py",
        "        if raw_v is False:\n            continue",
        "        if raw_v is None and False:\n            continue",
        # Deterministic first: the fuzzer finds it, but not on every run (an
        # unsupported value anywhere in a random attrs dict sends it to stock).
        "tests/unit/test_widgets.py tests/unit/test_form_templates.py tests/unit/test_fuzz_widgets.py",
    ),
    "M9 generation not checked (stale verification)": (
        "widgets.py",
        "    if cache is None or cache[0] != gen:",
        "    if cache is None:",
        "tests/unit/test_widgets.py",
    ),
    "M10 lazy SafeString result escaped (the bug the tests found)": (
        "widgets.py",
        "    if t is SafeString:\n        return str.__str__(r)",
        "    if t is SafeString:\n        return _escape(r)",
        "tests/unit/test_widgets.py",
    ),
    "M11 uncached template loaders accepted": (
        "widgets.py",
        "    if any(type(loader) not in _STABLE_LOADERS for loader in engine.template_loaders):\n        return False\n",
        "",
        "tests/unit/test_widgets.py",
    ),
    # --- select / textarea / admin date-time / labels / error lists ----------------
    "S1 custom option template accepted": (
        "widgets.py",
        "    if type(template_name) is not str or template_name != SELECT_OPTION:\n        return None\n",
        "",
        "tests/unit/test_form_templates.py",
    ),
    "S2 callable group name not detected": (
        "widgets.py",
        "    if t is not str and t is not SafeString and not _is_lazy(group_name):\n        return _FAIL\n",
        "",
        "tests/unit/test_form_templates.py",
    ),
    "S3 ModelChoiceIteratorValue input value compared with `is not None`": (
        "widgets.py",
        "    if wvalue is None or (type(wvalue) is _MCIV and not _ne_none(wvalue)):",
        "    if wvalue is None:",
        "tests/unit/test_form_templates.py",
    ),
    "S4 stringformat's swallowed exceptions propagate": (
        "widgets.py",
        "        except (ValueError, TypeError):  # stringformat swallows these",
        "        except ZeroDivisionError:",
        "tests/unit/test_form_templates.py",
    ),
    "S5 non-str textarea value rendered": (
        "widgets.py",
        "        if t is not str and t is not SafeString:\n            return None\n        body",
        "        body",
        "tests/unit/test_form_templates.py",
    ),
    "S6 any split sub-template accepted": (
        "widgets.py",
        "    if type(sub_template) is not str or sub_template not in _SPLIT_SUBTEMPLATES:",
        "    if type(sub_template) is not str:",
        "tests/unit/test_form_templates.py",
    ),
    "S7 callable split id not detected": (
        "widgets.py",
        "    if outer_id is not None and t is not str and t is not SafeString:\n        return None\n",
        "",
        "tests/unit/test_form_templates.py",
    ),
    "S8 callable label use_tag not detected": (
        "widgets.py",
        "    if type(use_tag) is not bool:\n        return None\n",
        "",
        "tests/unit/test_form_templates.py",
    ),
    "S9 ErrorList subclasses accepted": (
        "widgets.py",
        "    if type(errors) is _ERROR_LIST and type(errors.data)",
        "    if type(errors.data)",
        "tests/unit/test_form_templates.py",
    ),
    "S10 RenderableMixin.__str__ not patched": (
        "__init__.py",
        'for attr in ("render", "__str__", "__html__"):',
        'for attr in ("render",):',
        "tests/unit/test_form_templates.py",
    ),
    # --- radio / checkbox lists ---------------------------------------------------
    "R1 custom radio/checkbox option template accepted": (
        "widgets.py",
        "    if type(template_name) is not str or template_name not in _CHOICE_OPTIONS:",
        "    if type(template_name) is not str:",
        "tests/unit/test_form_templates.py",
    ),
    "R2 non-str multiple_input id accepted": (
        "widgets.py",
        "    if t is not str and t is not SafeString:\n        return _FAIL\n",
        "",
        "tests/unit/test_form_templates.py",
    ),
    "R3 callable wrap_label not detected": (
        "widgets.py",
        "    if type(wrap_label) is not bool or type(attrs) is not dict:",
        "    if type(attrs) is not dict:",
        "tests/unit/test_form_templates.py",
    ),
    "R4 `!= None` exception propagates": (
        "widgets.py",
        "    except Exception:  # noqa: BLE001\n        return False",
        "    except ZeroDivisionError:\n        return False",
        "tests/unit/test_form_templates.py",
    ),
    # --- form layout ---------------------------------------------------------------
    "F1 BoundField subclass accepted in div.html": (
        "widgets.py",
        " or type(item[0]) is not _BOUND_FIELD:",
        ":",
        "tests/unit/test_form_templates.py",
    ),
    "F2 BoundField subclass accepted in field.html": (
        "widgets.py",
        "    if type(bf) is not _BOUND_FIELD:\n        return None\n",
        "",
        "tests/unit/test_form_templates.py",
    ),
    "F3 callable form errors not called": (
        "widgets.py",
        " or callable(errors):",
        ":",
        "tests/unit/test_form_templates.py",
    ),
    "F4 silent_variable_failure raised": (
        "widgets.py",
        '        if getattr(e, "silent_variable_failure", False):\n            return ""',
        '        if False:\n            return ""',
        "tests/unit/test_form_templates.py",
    ),
    "F5 alters_data method called": (
        "widgets.py",
        '            elif getattr(v, "alters_data", False):',
        "            elif False:",
        "tests/unit/test_form_templates.py",
    ),
    "F6 do_not_call_in_templates object called": (
        "widgets.py",
        '            if getattr(v, "do_not_call_in_templates", False):',
        "            if False:",
        "tests/unit/test_form_templates.py",
    ),
    # --- dates -------------------------------------------------------------------
    "D1 'O' treated as timezone-free": (
        "dates.py",
        '_TZ_CHARS = frozenset("eIOTZr")',
        '_TZ_CHARS = frozenset("eITZr")',
        "tests/unit/test_dates.py",
    ),
    "D2 'y' not zero-padded": (
        "dates.py",
        '"y": ("%02d", "d.year % 100"),',
        '"y": ("%d", "d.year % 100"),',
        "tests/unit/test_dates.py",
    ),
    "D3 date + time char not left to stock": (
        "dates.py",
        "(_datetime_ok(value) if t is datetime.datetime else plan[1])",
        "(_datetime_ok(value) if t is datetime.datetime else True)",
        "tests/unit/test_dates.py",
    ),
    "D4 naive datetime skips get_default_timezone()": (
        "dates.py",
        "        tz = dateformat.get_default_timezone()",
        "        return True",
        "tests/unit/test_dates.py",
    ),
    "D5 any tzinfo accepted": (
        "dates.py",
        "    return type(tz) in _TZ_TYPES",
        "    return True",
        "tests/unit/test_dates.py",
    ),
    "D6 backslash escapes not applied": (
        "dates.py",
        'template.append(dateformat.re_escaped.sub(r"\\1", piece).replace("%", "%%"))',
        'template.append(piece.replace("%", "%%"))',
        "tests/unit/test_dates.py tests/unit/test_fuzz_dates.py",
    ),
    "D7 subclasses accepted": (
        "dates.py",
        "        and (t is datetime.datetime or t is datetime.date)\n",
        "        and isinstance(value, datetime.date)\n",
        "tests/unit/test_dates.py",
    ),
    # --- numbers -----------------------------------------------------------------
    "N1 mocked get_format bypassed": (
        "numbers.py",
        "    if not _ON or formats.get_format is not STOCK_GET_FORMAT:",
        "    if not _ON:",
        "tests/unit/test_numbers.py",
    ),
    "N2 small-value cutoff dropped": (
        "numbers.py",
        '            number = Decimal("0")\n',
        "            pass\n",
        "tests/unit/test_numbers.py",
    ),
    "N3 grouping ignored": (
        "numbers.py",
        "    if use_grouping:\n        int_part =",
        "    if False:\n        int_part =",
        "tests/unit/test_numbers.py",
    ),
    "N4 decimal_pos truncation lost": (
        "numbers.py",
        "            dec_part = dec_part[:decimal_pos]",
        "            pass",
        "tests/unit/test_numbers.py",
    ),
    "N5 uneven groups not followed": (
        "numbers.py",
        "            size = sizes.pop() or size",
        "            sizes.pop()",
        "tests/unit/test_numbers.py",
    ),
    "N6 0 ends the grouping instead of repeating": (
        "numbers.py",
        "            size = sizes.pop() or size",
        "            size = sizes.pop()",
        "tests/unit/test_numbers.py",
    ),
    "N7 grouped integer returned ungrouped": (
        "numbers.py",
        "        if not decimal_pos and not use_grouping:",
        "        if not decimal_pos:",
        "tests/unit/test_numbers.py",
    ),
    "N8 unusual grouping or separator accepted": (
        "numbers.py",
        "    if (use_grouping and not _can_group(grouping, thousand_sep)) or not (",
        "    if not (",
        "tests/unit/test_numbers.py",
    ),
    "P1 callable per-field errors not detected": (
        "widgets.py",
        "        if field_errors and callable(item[1]):",
        "        if False:",
        "tests/unit/test_form_templates.py",
    ),
    # --- escaping ------------------------------------------------------------------
    "E1 str subclass accepted by conditional_escape": (
        "escaping.py",
        "        if t is str:\n            return django_html.escape(text)",
        "        if isinstance(text, str) and not isinstance(text, SafeString):\n            return django_html.escape(text)",
        "tests/unit/test_escaping.py",
    ),
    "E2 str subclass accepted by mark_safe": (
        "escaping.py",
        "        if t is str:\n            return SafeString(s)",
        "        if isinstance(s, str):\n            return SafeString(s)",
        "tests/unit/test_escaping.py",
    ),
    "E3 replaced django.utils.html.escape ignored": (
        "escaping.py",
        "        if t is str:\n            return django_html.escape(text)",
        "        if t is str:\n            return escape(text)",
        "tests/unit/test_escaping.py",
    ),
    "E4 escape keeps an already safe string": (
        "escaping.py",
        "            return SafeString(html.escape(text))",
        "            return text if t is SafeString else SafeString(html.escape(text))",
        "tests/unit/test_escaping.py",
    ),
    "E5 replacements not named after stock": (
        "escaping.py",
        "    return lambda fn: functools.update_wrapper(fn, stock)",
        "    return lambda fn: fn",
        "tests/unit/test_escaping.py",
    ),
    "E6 lazy string escaped at once": (
        "escaping.py",
        "            return _LAZY_ESCAPE(text)",
        "            return _ESCAPE(text)",
        "tests/unit/test_escaping.py",
    ),
    "E7 lazy string marked safe at once": (
        "escaping.py",
        "            return _LAZY_MARK_SAFE(s)",
        "            return _MARK_SAFE(s)",
        "tests/unit/test_escaping.py",
    ),
    "E8 lazy string not evaluated by conditional_escape": (
        "escaping.py",
        "            text = str(text)",
        "            pass",
        "tests/unit/test_escaping.py",
    ),
    "E9 __html__ ignored by conditional_escape": (
        "escaping.py",
        '        if hasattr(text, "__html__"):',
        "        if False:",
        "tests/unit/test_escaping.py",
    ),
    "E10 other types escaped without django.utils.html.escape": (
        "escaping.py",
        "            return text.__html__()  # ty: ignore[not-callable]\n        return django_html.escape(text)",
        "            return text.__html__()  # ty: ignore[not-callable]\n        return escape(text)",
        "tests/unit/test_escaping.py",
    ),
    # --- text ---------------------------------------------------------------------
    "T1 combining characters counted": (
        "text.py",
        "        and text.isascii()\n",
        "",
        "tests/unit/test_text.py",
    ),
    "T2 text that fits is cut": (
        "text.py",
        "if len(text) <= length:",
        "if len(text) <= keep:",
        "tests/unit/test_text.py",
    ),
    "T3 suffix not counted": (
        "text.py",
        "text[:keep]",
        "text[:length]",
        "tests/unit/test_text.py",
    ),
    "T4 bad suffix not noticed when nothing is cut": (
        "text.py",
        "        keep = django_text.calculate_truncate_chars_length(length, truncate)\n        if len(text) <= length:\n            return text\n",
        "        if len(text) <= length:\n            return text\n        keep = django_text.calculate_truncate_chars_length(length, truncate)\n",
        "tests/unit/test_text.py",
    ),
    "T5 str subclass accepted": (
        "text.py",
        "(t is str or t is SafeString)",
        "isinstance(text, str)",
        "tests/unit/test_text.py",
    ),
    "T6 length below 1 accepted": (
        "text.py",
        "        and length > 0\n",
        "",
        "tests/unit/test_text.py",
    ),
    # --- row links ----------------------------------------------------------------
    "L1 bool key accepted": (
        "row_links.py",
        "type(pk) is int and",
        "isinstance(pk, int) and",
        "tests/unit/test_row_links.py",
    ),
    "L2 negative key accepted": (
        "row_links.py",
        " and pk >= 0:",
        ":",
        "tests/unit/test_row_links.py",
    ),
    "L3 replaced reverse ignored": (
        "row_links.py",
        " and _main.reverse is STOCK_REVERSE",
        "",
        "tests/unit/test_row_links.py",
    ),
    "L4 replaced quote ignored": (
        "row_links.py",
        " and _main.quote is STOCK_QUOTE",
        "",
        "tests/unit/test_row_links.py",
    ),
    "L5 link kept after clear_url_caches()": (
        "row_links.py",
        "if link is not None and link[0] is get_resolver(urlconf):",
        "if link is not None:",
        "tests/unit/test_row_links.py",
    ),
    "L6 custom converter accepted": (
        "row_links.py",
        "if len(params) != 1 or type(converters.get(params[0])) not in _DIGIT_CONVERTERS:",
        "if len(params) != 1:",
        "tests/unit/test_row_links.py",
    ),
    "L7 URL regex not checked": (
        "row_links.py",
        '        or regex not in {re.escape(before) + group + re.escape(after) + e for e in (r"\\Z", r"\\z")}\n',
        "",
        "tests/unit/test_row_links.py",
    ),
    "L8 language not in the key": (
        "row_links.py",
        "key = (urlconf, prefix, get_language(), *model)",
        "key = (urlconf, prefix, *model)",
        "tests/unit/test_row_links.py",
    ),
    "L9 script prefix not in the key": (
        "row_links.py",
        "key = (urlconf, prefix, get_language(), *model)",
        "key = (urlconf, get_language(), *model)",
        "tests/unit/test_row_links.py",
    ),
    "L10 first URL not compared with reverse()": (
        "row_links.py",
        'if ends is None or f"{ends[0]}{pk}{ends[1]}" != url:',
        "if ends is None:",
        "tests/unit/test_row_links.py",
    ),
    "L11 another library's patch replaced": (
        "row_links.py",
        '        if getattr(fn, "__globals__", None) is not vars(module):\n            return\n',
        "        pass\n",
        "tests/unit/test_row_links.py",
    ),
    "L12 not installed after a settings-module install": (
        "__init__.py",
        "        _install_row_links(late=True)\n        selfcheck.reapply()",
        "        selfcheck.reapply()",
        "tests/unit/test_row_links.py",
    ),
    "L13 early install of row links alone forgotten": (
        "__init__.py",
        "        if _patches or _features:",
        "        if _patches:",
        "tests/unit/test_row_links.py",
    ),
    # --- version gate and startup self-test -------------------------------------
    "G1 untested Django patched anyway": (
        "__init__.py",
        "        if disabled_reason is not None and not allow_untested_django:",
        "        if False:",
        "tests/unit/test_version_gate.py",
    ),
    "G2 self-test failure not acted on": (
        "selfcheck.py",
        "        if failure is not None:\n            _disable(feature, failure)\n    return dict(results)",
        "    return dict(results)",
        "tests/unit/test_selfcheck.py",
    ),
    "G3 stock side rendered with fast paths on": (
        "selfcheck.py",
        "    widgets._ON = dates._ON = numbers._ON = escaping._ON = text._ON = row_links._ON = False",
        "    pass",
        "tests/unit/test_selfcheck.py",
    ),
    "G4 reinstall forgets earlier failures": (
        "__init__.py",
        "        selfcheck.reapply()",
        "        pass",
        "tests/unit/test_selfcheck.py",
    ),
    "G5 install never runs the self-test": (
        "__init__.py",
        "            ensure_self_test()",
        "            pass",
        "tests/unit/test_selfcheck.py",
    ),
    "G6 re-run cannot switch a fixed feature back on": (
        "selfcheck.py",
        "            _enable(feature)",
        "            pass",
        "tests/unit/test_selfcheck.py",
    ),
    "G7 check misses uncached loaders": (
        "checks.py",
        "    if any(type(loader) not in widgets._STABLE_LOADERS for loader in engine.template_loaders):",
        "    if False:",
        "tests/unit/test_checks.py",
    ),
    # --- install -----------------------------------------------------------------
    "I1 uninstall leaves late importers patched": (
        "__init__.py",
        "        _sweep()\n",
        "",
        "tests/unit/test_install.py",
    ),
}


def run(key, spec):
    fname, old, new, tests = spec
    path = SRC / fname
    original = path.read_text()
    if original.count(old) != 1:
        return key, "BROKEN (pattern not found exactly once)"
    path.write_text(original.replace(old, new))
    try:
        r = subprocess.run(
            [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *tests.split()],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
    finally:
        path.write_text(original)
    last = (r.stdout.strip().splitlines() or ["?"])[-1]
    return key, ("killed" if r.returncode != 0 else "SURVIVED") + f"  ({last})"


def main():
    wanted = sys.argv[1:]
    survived = 0
    for name, spec in MUTATIONS.items():
        if wanted and name.split()[0] not in wanted:
            continue
        key, verdict = run(name, spec)
        survived += not verdict.startswith("killed")
        print(f"{key:50s} {verdict}", flush=True)
    sys.exit(1 if survived else 0)


if __name__ == "__main__":
    main()
