from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .services import build_group_tables, build_knockout_stages, get_snapshot


@login_required
def index(request):
    return render(request, "tournament/index.html")


@login_required
def groups(request):
    snapshot = get_snapshot()
    return render(
        request,
        "tournament/groups.html",
        {
            "groups": build_group_tables(snapshot.payload),
            "snapshot": snapshot,
        },
    )


@login_required
def knockouts(request):
    snapshot = get_snapshot()
    return render(
        request,
        "tournament/knockouts.html",
        {
            "stages": build_knockout_stages(snapshot.payload),
            "snapshot": snapshot,
        },
    )
