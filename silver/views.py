import re

from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from accounts.access import admin_required
from bronze.models import Snapshot

from . import datasets, packs, spending
from .automap import CHOSEN, GUESSED, MATCHED, UNAVAILABLE, column_keys, normalise, resolve
from .build import build_stale, rebuild
from .mappings import BY_SOURCE, FAIL, MAPPINGS, Mapping
from .models import Acceptance, Build, MappingChoice

AUTO, NONE = "auto", "none"


def examples(snapshot: Snapshot) -> list[str]:
    """A few different values from each source column."""
    found = [[] for _ in snapshot.columns]
    for _, values in snapshot.cells(stop=200):
        for seen, value in zip(found, values, strict=False):
            value = value.strip()
            if value and len(seen) < 3 and value[:40] not in seen:
                seen.append(value[:40])
    return [", ".join(seen) for seen in found]


def read_choices(post, mapping: Mapping, keys: list[str], unused: list[int]):
    """Turn the submitted form into (targets, extras, ignored, errors)."""
    targets, extras, ignored, errors = {}, {}, [], []
    for column in mapping.columns:
        value = post.get(f"target:{column.target}", AUTO)
        if value == NONE and column.if_missing != FAIL:
            targets[column.target] = ""
        elif value in keys:
            if value in targets.values():
                errors.append(f"{column.target}: that source column is already used.")
            targets[column.target] = value
        elif value != AUTO:
            errors.append(f"{column.target}: choose a source column.")
    reserved = {column.target for column in mapping.columns} | mapping.constants.keys()
    dropped = {normalise(name) for name in mapping.drop}
    for key in (keys[position] for position in unused):
        if key in targets.values():
            continue
        typed = post.get(f"extra:{key}", "").strip()
        name = re.sub(r"[^a-z0-9]+", "_", typed.lower()).strip("_")[:100]
        if typed and not name:
            errors.append(f'"{typed}" needs at least one letter or number.')
        elif name in reserved or name in extras.values():
            errors.append(f'The name "{name}" is already used.')
        elif name:
            extras[key] = name
        elif key not in dropped:
            ignored.append(key)
    return targets, extras, ignored, errors


def for_claude(mapping: Mapping, snapshot: Snapshot, choice: MappingChoice) -> str:
    """This install's choices as a request to make them a rule for everyone."""
    names = dict(zip(column_keys(snapshot.columns), snapshot.columns, strict=True))
    lines = [
        f"Please add this to the {mapping.source.split('_')[0].upper()} rule pack, for the file "
        f'"{mapping.title}" ({mapping.source}), as published on {snapshot.ingested_at:%-d %B %Y}:'
    ]
    for target, key in choice.targets.items():
        if key == "":
            lines.append(f"- {target} isn't in this file any more.")
        elif key in names:
            lines.append(f'- the column "{names[key]}" is {target}.')
    for key, name in choice.extras.items():
        if key in names:
            lines.append(f'- keep the column "{names[key]}" as {name}.')
    if ignored := [f'"{names[key]}"' for key in choice.ignored if key in names]:
        lines.append(f"- leave out {', '.join(ignored)}.")
    lines.append("Check it against the saved versions before releasing a new pack.")
    return "\n".join(lines)


@never_cache
@admin_required
@require_http_methods(["GET", "POST"])
def mapping_page(request, source):
    mapping = next((m for m in MAPPINGS if m.source == source), None)
    snapshot = Snapshot.objects.filter(source=source).first()
    if mapping is None:
        raise Http404
    if snapshot is None:
        return render(request, "silver/mapping.html", {"mapping": mapping})
    keys = column_keys(snapshot.columns)
    choice = MappingChoice.objects.filter(source=source).first()
    result = resolve(mapping, snapshot, choice)
    used = set(result.positions.values())
    unused = [position for position in range(len(keys)) if position not in used]

    errors = []
    if request.method == "POST":
        if "reset" in request.POST:
            MappingChoice.objects.filter(source=source).delete()
        elif request.POST.get("snapshot") != str(snapshot.pk):
            errors = ["A newer version arrived while this page was open. Check it and save again."]
        else:
            targets, extras, ignored, errors = read_choices(request.POST, mapping, keys, unused)
            if not errors:
                MappingChoice.objects.update_or_create(
                    source=source,
                    defaults={"targets": targets, "extras": extras, "ignored": ignored},
                )
        if not errors:
            rebuild(mapping, snapshot)
            return redirect("mapping", source=source)

    automatic = resolve(mapping, snapshot, None) if choice else result
    posted = request.POST if errors else {}
    shown = examples(snapshot)
    labels = {
        CHOSEN: "Chosen by you",
        MATCHED: "Matched by name",
        GUESSED: "Best guess. Saving confirms it",
        UNAVAILABLE: "Not available",
    }
    columns = []
    for column in mapping.columns:
        how, position = result.how[column.target], result.positions.get(column.target)
        selected = AUTO
        if how in (CHOSEN, GUESSED):
            selected = keys[position]
        elif choice and choice.targets.get(column.target) == "":
            selected = NONE
        auto_position = automatic.positions.get(column.target)
        columns.append(
            {
                "target": column.target,
                "required": column.if_missing == FAIL,
                "status": labels.get(how, "Nothing found"),
                "check": how not in (CHOSEN, MATCHED, UNAVAILABLE),
                "examples": "" if position is None else shown[position],
                "selected": posted.get(f"target:{column.target}", selected),
                "automatic": "nothing found"
                if auto_position is None
                else snapshot.columns[auto_position] or "(no name)",
            }
        )
    extra_names = {position: name for name, position in result.extras.items()}
    return render(
        request,
        "silver/mapping.html",
        {
            "mapping": mapping,
            "snapshot": snapshot,
            "columns": columns,
            "options": [
                (key, name or "(no name)") for key, name in zip(keys, snapshot.columns, strict=True)
            ],
            "unused": [
                {
                    "key": keys[position],
                    "name": snapshot.columns[position] or "(no name)",
                    "examples": shown[position],
                    "new": position in result.new,
                    "extra": posted.get(f"extra:{keys[position]}", extra_names.get(position, "")),
                }
                for position in unused
            ],
            "last": Build.objects.filter(source=source).first(),
            "has_choice": choice is not None,
            "for_claude": for_claude(mapping, snapshot, choice) if choice else "",
            "errors": errors,
        },
        status=400 if errors else 200,
    )


@admin_required
@require_POST
def accept(request, source):
    """Load a version the checks held back. Only the version shown, and only as it was then."""
    mapping = BY_SOURCE.get(source)
    last = Build.objects.filter(source=source).first()
    is_spending = source.startswith("lfr_")
    is_table = source.partition(".")[0] in packs.TABLES and "." in source
    if (mapping is None and not is_spending and not is_table) or last is None:
        raise Http404
    if last.held and request.POST.get("build") == str(last.pk):
        Acceptance.objects.create(
            source=source,
            snapshot=last.snapshot,
            mapping_hash=last.mapping_hash,
            problems=last.problems,
            accepted_by=request.user.username,
        )
        if is_spending:
            spending.build_spending(only=source)
        elif is_table:
            datasets.build_all(only=source)
        else:
            rebuild(mapping, last.snapshot)
    return redirect("data")


@admin_required
@require_POST
def choose_pack(request, pk):
    """Use a waiting pack, decline it, or go back to one used before."""
    from . import packs
    from .models import RulePack

    pack = get_object_or_404(RulePack, pk=pk)
    action = request.POST.get("action")
    if action == "use" and pack.state in (RulePack.State.WAITING, RulePack.State.OLD):
        packs.activate(pack, by=request.user.username)
        build_stale()
    elif action == "decline" and pack.state == RulePack.State.WAITING:
        pack.state = RulePack.State.REFUSED
        pack.reason = f"Declined by {request.user.username}. {pack.reason}"
        pack.decided_by = request.user.username
        pack.save()
    return redirect("data")
