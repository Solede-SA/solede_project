"""Project, Task e Timesheet: ciò che l'elenco mostra si apre, e nessuno si prende ciò che non è suo."""

import frappe
from frappe.core.doctype.user_permission.test_user_permission import create_user
from frappe.tests import IntegrationTestCase

from solede_project.api import task_timer_api, timesheet_hooks
from solede_project.tests.righe import riga


def _utente(prefisso, *ruoli):
	return create_user(f"{prefisso}-{frappe.generate_hash(length=8)}@example.com", *ruoli).name


class TestPermessiProgetti(IntegrationTestCase):
	def setUp(self):
		self.responsabile = _utente("resp", "Projects Manager")
		self.utente = _utente("an", "Projects User")
		# Un indirizzo che contiene quello dell'utente: il confronto sull'assegnatario dev'essere esatto
		self.quasi_omonimo = create_user(f"iv{self.utente}", "Projects User").name

		suo, altrui = riga("Project", project_manager=self.responsabile), riga("Project")
		self.documenti = {
			"progetto suo": suo,
			"progetto altrui": altrui,
			"attività assegnata": riga("Task", project=suo.name, _assign=frappe.as_json([self.utente])),
			"attività altrui": riga("Task", project=altrui.name, _assign=frappe.as_json([self.quasi_omonimo])),
			"attività senza progetto": riga("Task"),
			"ore sue": riga("Timesheet", owner=self.utente, parent_project=suo.name),
			"ore altrui": riga("Timesheet", owner=self.quasi_omonimo, parent_project=altrui.name),
			"ore senza progetto": riga("Timesheet", owner=self.quasi_omonimo),
		}

	def _puo(self, utente, permesso):
		"""I nomi dei documenti su cui l'utente ha quel permesso, coi permessi veri dei suoi ruoli."""
		return {
			nome
			for nome, documento in self.documenti.items()
			if frappe.has_permission(documento.doctype, permesso, doc=documento.name, user=utente)
		}

	def _in_elenco(self, utente):
		return {
			nome
			for nome, documento in self.documenti.items()
			if frappe.get_list(documento.doctype, filters={"name": documento.name}, user=utente)
		}

	def test_cio_che_l_elenco_mostra_si_apre(self):
		attesi = {
			self.utente: {"progetto suo", "attività assegnata", "ore sue"},
			self.quasi_omonimo: {"progetto altrui", "attività altrui", "ore altrui", "ore senza progetto"},
			self.responsabile: {"progetto suo", "attività assegnata", "attività senza progetto", "ore sue", "ore senza progetto"},
		}
		for utente, attesa in attesi.items():
			with self.subTest(utente=utente):
				self.assertEqual(self._in_elenco(utente), attesa)
				self.assertEqual(self._puo(utente, "read"), attesa)

	def test_il_projects_user_non_modifica_il_progetto_e_non_elimina_le_attivita(self):
		self.assertEqual(self._puo(self.utente, "write"), {"attività assegnata", "ore sue"})
		self.assertNotIn("attività assegnata", self._puo(self.utente, "delete"))
		self.assertNotIn("progetto suo", self._puo(self.utente, "delete"))
		for doctype in ("Project", "Task"):
			nuovo = frappe.get_doc({"doctype": doctype, "_assign": frappe.as_json([self.utente])})
			with self.subTest(crea=doctype):
				self.assertFalse(frappe.has_permission(doctype, "create", doc=nuovo, user=self.utente))
		proprio = frappe.get_doc({"doctype": "Timesheet", "owner": self.utente})
		self.assertTrue(frappe.has_permission("Timesheet", "create", doc=proprio, user=self.utente))

	def _con(self, nome, **valori):
		"""Il documento com'è in memoria dopo `frappe.client.set_value`: riletto e poi modificato."""
		documento = frappe.get_doc(self.documenti[nome].doctype, self.documenti[nome].name)
		documento.update(valori)
		return documento

	def test_nessuno_si_prende_un_documento_scrivendosi_dentro(self):
		"""`frappe.client.set_value` modifica il documento in memoria e poi chiede il permesso: il
		controllo guarda anche ciò che è in archivio, quindi chi si scrive tra gli assegnatari, come
		proprietario o come responsabile resta fuori."""
		suo = self.documenti["progetto suo"].name
		furti = (
			(self.utente, self._con("attività altrui", _assign=frappe.as_json([self.utente]))),
			(self.utente, self._con("ore altrui", owner=self.utente)),
			(self.responsabile, self._con("progetto altrui", project_manager=self.responsabile)),
			(self.responsabile, self._con("attività altrui", project=suo)),
			(self.responsabile, self._con("ore altrui", parent_project=suo)),
		)
		for utente, documento in furti:
			with self.subTest(utente=utente, documento=documento.name):
				self.assertFalse(frappe.has_permission(documento.doctype, "write", doc=documento, user=utente))

	def test_nessuno_sposta_un_documento_dove_non_potrebbe_crearlo(self):
		"""Il Projects User che sposta la sua attività in un altro progetto aprirebbe quel progetto;
		il responsabile non mette attività e ore nei progetti altrui."""
		altrui = self.documenti["progetto altrui"].name
		spostamenti = (
			(self.utente, self._con("attività assegnata", project=altrui)),
			(self.responsabile, self._con("attività assegnata", project=altrui)),
			(self.responsabile, self._con("attività senza progetto", project=altrui)),
			(self.responsabile, self._con("ore sue", parent_project=altrui)),
		)
		for utente, documento in spostamenti:
			with self.subTest(utente=utente, documento=documento.name):
				self.assertFalse(frappe.has_permission(documento.doctype, "write", doc=documento, user=utente))
		# senza spostarla, la sua attività la aggiorna
		aggiornata = self._con("attività assegnata", status="Working")
		self.assertTrue(frappe.has_permission("Task", "write", doc=aggiornata, user=self.utente))

	def test_alla_creazione_non_vale_il_nome_di_un_documento_altrui(self):
		"""Il permesso di creare si chiede prima che il documento abbia il suo nome: dichiarare quello
		di una propria attività non fa nascere un'attività nel progetto di un altro."""
		altrui = self.documenti["progetto altrui"].name
		for doctype, mio, campo in (("Task", "attività assegnata", "project"), ("Timesheet", "ore sue", "parent_project")):
			nuovo = frappe.get_doc({"doctype": doctype, "name": self.documenti[mio].name, campo: altrui})
			with self.subTest(doctype=doctype):
				self.assertFalse(frappe.has_permission(doctype, "create", doc=nuovo, user=self.responsabile))
		proprio = frappe.get_doc({"doctype": "Task", "project": self.documenti["progetto suo"].name})
		self.assertTrue(frappe.has_permission("Task", "create", doc=proprio, user=self.responsabile))

	def test_nessuno_si_assegna_da_solo_un_attivita_altrui(self):
		"""Un ToDo lo crea chiunque, e il ToDo scrive l'assegnatario sull'attività: senza permesso
		su quell'attività il ToDo è rifiutato, e l'attività resta chiusa."""
		altrui, sua = self.documenti["attività altrui"].name, self.documenti["attività assegnata"].name

		def assegna(attivita):
			return frappe.get_doc(
				{"doctype": "ToDo", "description": "prova", "reference_type": "Task", "reference_name": attivita, "allocated_to": self.utente}
			).insert()

		with self.set_user(self.utente):
			self.assertRaises(frappe.PermissionError, assegna, altrui)
			mio = assegna(sua)
			mio.reference_name = altrui
			self.assertRaises(frappe.PermissionError, mio.save)
		self.assertFalse(frappe.has_permission("Task", "read", doc=altrui, user=self.utente))
		with self.set_user(self.responsabile):
			self.assertRaises(frappe.PermissionError, assegna, altrui)

	def test_un_foglio_ore_non_si_collega_a_un_attivita_altrui(self):
		"""Il collegamento riscrive il foglio collegato e il timer dell'attività: serve poterla modificare."""

		def collega(nome):
			foglio = frappe.get_doc({"doctype": "Timesheet", "task": self.documenti[nome].name})
			timesheet_hooks.validate_task_relationship(foglio)

		with self.set_user(self.utente):
			self.assertRaises(frappe.PermissionError, collega, "attività altrui")
			collega("attività assegnata")

	def test_i_timer_degli_altri_solo_sulle_attivita_che_si_possono_aprire(self):
		altrui = self.documenti["attività altrui"]
		collega = riga("Employee", user_id=self.quasi_omonimo)
		foglio = riga("Timesheet", employee=collega.name, owner=self.quasi_omonimo)
		frappe.db.set_value("Task", altrui.name, {"timer_running": 1, "linked_timesheet": foglio.name})

		def timer_del_collega():
			return [timer.task_name for timer in task_timer_api.get_active_timers(employee=collega.name)]

		self.assertEqual(timer_del_collega(), [altrui.name])
		with self.set_user(self.utente):
			self.assertEqual(timer_del_collega(), [])
		with self.set_user(self.quasi_omonimo):
			self.assertEqual(timer_del_collega(), [altrui.name])

	def test_chi_non_ha_ruoli_dei_progetti_segue_i_permessi_dei_suoi_ruoli(self):
		"""Il controllo su misura non lo ferma e non gli regala nulla: decide Frappe."""
		contabile = _utente("conta", "Accounts User")
		for nome, documento in self.documenti.items():
			with self.subTest(documento=nome):
				self.assertEqual(
					frappe.has_permission(documento.doctype, "read", doc=documento.name, user=contabile),
					frappe.has_permission(documento.doctype, "read", user=contabile),
				)

	def test_chi_vede_tutto(self):
		supervisore = _utente("sup", "Projects Supervisor", "Projects User")
		self.assertEqual(self._puo(supervisore, "write"), set(self.documenti))
