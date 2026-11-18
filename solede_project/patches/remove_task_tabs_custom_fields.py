import frappe


def execute():
	"""ERPNext 16.60 ha una scheda «Tasks» standard (tasks_tab, tasks_html) sul Progetto:
	via i Custom Field della vecchia vista attività di solede_project, che ne usavano i nomi."""
	for fieldname in ("tasks_tab", "tasks_html", "completed_tasks_tab", "completed_tasks_html"):
		frappe.delete_doc("Custom Field", f"Project-{fieldname}", ignore_missing=True)
