"""I filtri dei rapporti arrivano dal browser: entrano nella query come parametri, mai nel testo."""

import frappe
from frappe.tests import IntegrationTestCase

from solede_project.condizioni import condizioni
from solede_project.solede_project.report.project_time_analysis import project_time_analysis
from solede_project.solede_project.report.task_group_analysis import task_group_analysis

OSTILE = "O'Brien') OR 1=1 -- "
PERIODO = {"from_date": "2020-01-01", "to_date": "2030-01-01"}
RAPPORTI = {
	"activity_type_analysis": ("activity_type", "project", "customer", "employee"),
	"customer_billing_summary": ("customer", "project"),
	"employee_timesheet_summary": ("employee", "project", "customer", "activity_type"),
	"project_time_analysis": ("project", "customer", "employee", "activity_type"),
	"task_group_analysis": ("project", "parent_task"),
	"task_time_details": ("task", "project", "employee", "status"),
}


class TestCondizioni(IntegrationTestCase):
	def test_il_testo_porta_solo_segnaposto(self):
		filters = {"project": OSTILE, "employee": ["HR-EMP-1", "HR-EMP-2"], "status": ""}
		testo = condizioni(filters, {"project": "t.project", "employee": "ts.employee", "status": "t.status"})
		self.assertEqual(testo, " AND t.project IN %(scelta_project)s AND ts.employee IN %(scelta_employee)s")
		self.assertEqual(filters["scelta_project"], [OSTILE])
		self.assertEqual(filters["scelta_employee"], ["HR-EMP-1", "HR-EMP-2"])

	def test_un_filtro_ostile_non_trova_righe_e_non_rompe_la_query(self):
		for rapporto, filtri in RAPPORTI.items():
			esegui = frappe.get_attr(f"solede_project.solede_project.report.{rapporto}.{rapporto}.execute")
			for filtro in filtri:
				with self.subTest(rapporto=rapporto, filtro=filtro):
					self.assertEqual(esegui(frappe._dict(PERIODO, **{filtro: [OSTILE]}))[1], [])

	def test_anche_il_dettaglio_di_una_riga(self):
		"""Le query del dettaglio partono solo se il rapporto ha righe: qui si chiamano da sole."""
		for filtro in ("task_status", "employee", "activity_type"):
			with self.subTest(filtro=filtro):
				self.assertEqual(project_time_analysis.get_task_breakdown(OSTILE, frappe._dict(PERIODO, **{filtro: [OSTILE]})), [])
		self.assertEqual(task_group_analysis.get_task_breakdown(OSTILE, frappe._dict(PERIODO)), [])
