"""Ogni metodo esposto che ha un controllo rifiuta chi non ha permessi."""

import frappe
from frappe.tests import IntegrationTestCase

from solede_project.api import (
	project_api,
	project_permission,
	project_phase_api,
	quotation_api,
	task_timer_api,
	timer_alert_api,
	timer_utils,
)


def _riga(doctype):
	"""Una riga nuda, senza validazioni: al controllo sul documento basta che il nome esista."""
	nome = f"PROVA-PERMESSI-{frappe.generate_hash(length=8)}"
	frappe.get_doc({"doctype": doctype, "name": nome}).db_insert()
	return nome


class TestPermessiMetodi(IntegrationTestCase):
	def test_chi_non_ha_permessi_e_rifiutato(self):
		progetto, preventivo, dipendente = _riga("Project"), _riga("Quotation"), _riga("Employee")
		ricerca = {"txt": "", "searchfield": "name", "start": 0, "page_len": 20}
		periodo = {"from_date": "2030-01-01", "to_date": "2030-01-31"}
		ostili = (
			(project_api.create_sales_invoice_from_timesheet, {"project_name": progetto, **periodo}),
			(project_api.create_milestone_invoice, {"project_name": progetto, "milestone_name": "Acconto", "percentage": 10.0}),
			(quotation_api.create_project_from_quotation, {"quotation_name": preventivo}),
			(project_phase_api.get_project_phases, {"doctype": "Project Phase", "filters": {"parent": progetto}, **ricerca}),
			(project_phase_api.get_phase_summary, {"project_name": progetto}),
			(project_permission.get_project_manager_users, {"doctype": "User", "filters": None, **ricerca}),
			(task_timer_api.get_active_timers, {"employee": dipendente}),
			(timer_utils.get_active_timers_count, {}),
			(timer_alert_api.test_timer_alert, {"user_id": "altro@example.com", "company": "Prova"}),
		)
		# Guest non ha permessi sui documenti: basta a provare che il controllo c'è ed è il primo passo
		with self.set_user("Guest"):
			for metodo, argomenti in ostili:
				with self.subTest(metodo=metodo.__name__), self.assertRaises(frappe.PermissionError):
					metodo(**argomenti)
