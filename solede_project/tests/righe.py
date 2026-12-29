"""Righe di prova nude, comuni alle prove dei permessi."""

import frappe


def riga(doctype, **campi):
	"""Una riga senza validazioni: ai controlli bastano il nome e i campi che leggono. I campi si
	scrivono dopo: l'inserimento nudo non scrive `_assign` e mette come proprietario chi lo lancia."""
	nome = f"PROVA-PERMESSI-{frappe.generate_hash(length=8)}"
	frappe.get_doc({"doctype": doctype, "name": nome}).db_insert()
	if campi:
		frappe.db.set_value(doctype, nome, campi)
	return frappe.get_doc(doctype, nome)
