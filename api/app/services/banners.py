"""Banners chosen by admins (the data page's settings, services/site_settings.py), used instead of the tournament's
own image.

Some organizers upload tiny banners to the site; their tournaments get a sharper one from the frontend's
public/banners folder (or any address). Keyed by the start of the title for a series whose organizer also runs other
tournaments (banners_series), else by the organizer's site user id (banners_organizer, tournamentinfo.organizer_id).
"""

from .site_settings import current


def banner_for(organizer_id: str | None, title: str | None, image: str | None) -> str | None:
    """The series' or organizer's banner if there is one, else the tournament's own image."""
    settings = current()
    name = (title or "").casefold()
    for prefix, banner in settings.banners_series.items():
        if name.startswith(prefix.casefold()):
            return banner
    return settings.banners_organizer.get(organizer_id or "", image)
