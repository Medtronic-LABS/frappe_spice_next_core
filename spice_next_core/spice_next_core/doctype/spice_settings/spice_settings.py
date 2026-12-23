# Copyright (c) 2026, Medtronic Labs and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from spice_next_core.api.app_version_policy import version_settings_errors


class SpiceSettings(Document):
	def validate(self):
		errors = version_settings_errors(self)
		if errors:
			frappe.throw("<br>".join(errors), title=_("App Version Control"))
