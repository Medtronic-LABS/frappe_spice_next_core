"""
Version policy part of ``api/controls.get_controls``, kept free of Frappe imports
so it can be unit-tested without a site.

Spice Settings holds four values: the minimum and latest build code (Android
versionCode, the number the app compares) and the matching version names (only
shown to the user in the update messages). A User App Control row can override
the minimum code and name for one user, e.g. to let a QA account keep an older
build. A code of 0 means "not set".

The ``*_errors`` helpers are the doctypes' ``validate()`` rules, here so they
can be tested without a site.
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
	# The override's name only travels with its code, so a row can never pair
	# the system code with its own name.
	if override and _code(override.get("min_app_version_code")):
		min_code = _code(override.get("min_app_version_code"))
		if override.get("min_app_version"):
			min_name = override["min_app_version"]
	return {
		"minAppVersionCode": min_code,
		"minAppVersion": min_name,
		"latestAppVersionCode": _code(settings.get("latest_app_version_code")),
		"latestAppVersion": settings.get("latest_app_version") or "",
	}


def _name(value) -> str:
	return str(value or "").strip()


def version_settings_errors(settings) -> list:
	"""Problems with the version codes in Spice Settings; empty when valid.

	A minimum above the latest release would block every phone at once (e.g. a
	typo of 180 for 18), and a code without its name would show an update
	message with no version in it.
	"""
	errors = []
	min_code = _code(settings.get("min_app_version_code"))
	latest_code = _code(settings.get("latest_app_version_code"))
	if min_code and latest_code and latest_code < min_code:
		errors.append(
			f"Minimum App Version Code ({min_code}) is higher than Latest App Version "
			f"Code ({latest_code}). Every phone would have to update to a build that "
			"does not exist yet. Check both codes."
		)
	if min_code and not _name(settings.get("min_app_version")):
		errors.append(
			"Set Minimum App Version Name: it is shown in the update message once "
			"Minimum App Version Code is set."
		)
	if latest_code and not _name(settings.get("latest_app_version")):
		errors.append(
			"Set Latest App Version Name: it is shown in the update prompt once "
			"Latest App Version Code is set."
		)
	return errors


def override_errors(override) -> list:
	"""Problems with a User App Control version override; empty when valid.

	The override's name is only used together with its code (see
	merge_version_policy), so a name without a code would be ignored.
	"""
	if _name(override.get("min_app_version")) and not _code(override.get("min_app_version_code")):
		return [
			"Min App Version Name (Override) is only used with Min App Version Code "
			"(Override). Set the code too, or clear the name."
		]
	return []
