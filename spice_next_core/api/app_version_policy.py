"""
Version policy part of ``api/controls.get_controls``, kept free of Frappe imports
so it can be unit-tested without a site.

Spice Settings holds four values: the minimum and latest build code (Android
versionCode, the number the app compares) and the matching version names (only
shown to the user in the update messages). A User App Control row can override
the minimum code and name for one user, e.g. to let a QA account keep an older
build. A code of 0 means "not set".
"""


def _code(value) -> int:
	try:
		return max(int(value or 0), 0)
	except (TypeError, ValueError):
		return 0


def merge_version_policy(settings, override) -> dict:
	"""Builds the four version keys of the controls response.

	``settings`` is the Spice Settings doc (or any mapping with ``.get``);
	``override`` is the caller's User App Control values, or None.
	"""
	min_code = _code(settings.get("min_app_version_code"))
	min_name = settings.get("min_app_version") or ""
	if override:
		if _code(override.get("min_app_version_code")):
			min_code = _code(override.get("min_app_version_code"))
		if override.get("min_app_version"):
			min_name = override["min_app_version"]
	return {
		"minAppVersionCode": min_code,
		"minAppVersion": min_name,
		"latestAppVersionCode": _code(settings.get("latest_app_version_code")),
		"latestAppVersion": settings.get("latest_app_version") or "",
	}
