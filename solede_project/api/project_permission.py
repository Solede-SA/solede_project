# Copyright (c) 2024, Solede SA and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _


def sync_project_user_permission(doc, method=None):
    """
    Hook: on_update, after_insert
    Crea/aggiorna User Permission per il Project Manager.
    Il PM potrà vedere solo i progetti di cui è responsabile.
    """
    if not doc.project_manager:
        return

    # Verifica se l'utente ha il ruolo Projects Manager (non Supervisor)
    user_roles = frappe.get_roles(doc.project_manager)

    # Se l'utente è Supervisor, non serve User Permission (vede tutto)
    if "Projects Supervisor" in user_roles:
        return

    # Se non ha il ruolo Projects Manager, non fare nulla
    if "Projects Manager" not in user_roles:
        return

    # Verifica se esiste già una User Permission per questo progetto e utente
    existing = frappe.db.exists("User Permission", {
        "user": doc.project_manager,
        "allow": "Project",
        "for_value": doc.name
    })

    if not existing:
        # Crea nuova User Permission
        frappe.get_doc({
            "doctype": "User Permission",
            "user": doc.project_manager,
            "allow": "Project",
            "for_value": doc.name,
            "apply_to_all_doctypes": 1,
            "is_default": 0
        }).insert(ignore_permissions=True)

        frappe.msgprint(
            _("User Permission created for Project Manager {0}").format(doc.project_manager),
            indicator="green",
            alert=True
        )


def cleanup_old_project_manager_permission(doc, method=None):
    """
    Hook: validate
    Rimuove User Permission del vecchio Project Manager se cambiato.
    """
    if not doc.name or doc.is_new():
        return

    # Recupera il vecchio project_manager
    old_pm = frappe.db.get_value("Project", doc.name, "project_manager")

    if old_pm and old_pm != doc.project_manager:
        # Rimuovi la vecchia User Permission
        old_permission = frappe.db.get_value("User Permission", {
            "user": old_pm,
            "allow": "Project",
            "for_value": doc.name
        })

        if old_permission:
            frappe.delete_doc("User Permission", old_permission, ignore_permissions=True)
            frappe.msgprint(
                _("User Permission removed for previous Project Manager {0}").format(old_pm),
                indicator="orange",
                alert=True
            )


# Ciò che al Projects User basta: aprire il progetto dove lavora, aggiornare le attività assegnate.
_LETTURA = ("read", "select")
_LETTURA_E_SCRITTURA = (*_LETTURA, "write")


def _per_ruolo(user, tutto, del_responsabile, dell_utente):
    """
    La scala dei ruoli dei progetti, una volta sola per gli elenchi (`permission_query_conditions`)
    e per i controlli sul singolo documento (`has_permission`): ciò che un utente vede in elenco è
    ciò che può aprire.
    - Administrator e Projects Supervisor: `tutto`
    - Projects Manager: `del_responsabile(utente)`
    - Projects User: `dell_utente(utente)`
    - chi non ha ruoli dei progetti: `tutto`, cioè decidono i permessi dei suoi ruoli. Un controllo
      su misura può solo togliere, e per Frappe `None` vale rifiuto: mai restituirlo.
    """
    user = user or frappe.session.user
    if user == "Administrator":
        return tutto

    user_roles = frappe.get_roles(user)
    if "Projects Supervisor" in user_roles:
        return tutto
    if "Projects Manager" in user_roles:
        return del_responsabile(user)
    if "Projects User" in user_roles:
        return dell_utente(user)
    return tutto


def _assegnata_a(user):
    """Il filtro LIKE su `_assign` (elenco JSON di utenti) che trova solo quell'utente, per intero:
    senza le virgolette `an@x.ch` troverebbe anche `ivan@x.ch`, e `_` nel LIKE è un carattere jolly."""
    esatto = json.dumps(user)
    for speciale in ("\\", "%", "_"):
        esatto = esatto.replace(speciale, "\\" + speciale)
    return f"%{esatto}%"


def _prima_e_dopo(doc, campi, regola):
    """
    La regola deve valere su ciò che si sta per salvare e su ciò che è in archivio sotto quel nome.
    - In archivio: chi chiama `frappe.client.set_value` ha già modificato il documento in memoria,
      e potrebbe essersi scritto da solo come responsabile o proprietario.
    - In memoria: nessuno sposta un documento dove non potrebbe crearlo, e alla creazione (quando
      il nome dichiarato può essere di un documento altrui) è ciò che verrà scritto.
    """
    salvato = doc.name and frappe.db.get_value(doc.doctype, doc.name, campi, as_dict=True)
    return regola(doc) and (not salvato or regola(salvato))


def _dei_progetti_di(user, campo):
    """Condizione SQL: `campo` è vuoto oppure è un progetto di cui l'utente è responsabile."""
    return f"""
        (IFNULL({campo}, '') = '' OR {campo} IN (
            SELECT name FROM `tabProject` WHERE project_manager = {frappe.db.escape(user)}
        ))
    """


def _responsabile_di(project, user):
    return not project or frappe.db.get_value("Project", project, "project_manager") == user


def get_permission_query_conditions(user):
    """Project in elenco: il responsabile i suoi, il Projects User quelli dove ha attività assegnate."""
    return _per_ruolo(
        user,
        "",
        lambda u: f"(`tabProject`.project_manager = {frappe.db.escape(u)})",
        lambda u: f"""
            `tabProject`.name IN (
                SELECT DISTINCT project FROM `tabTask`
                WHERE _assign LIKE {frappe.db.escape(_assegnata_a(u))}
                AND project IS NOT NULL
            )
        """,
    )


def has_permission(doc, ptype, user):
    """Project: il responsabile i suoi. Il Projects User apre, senza modificarli, quelli dove ha
    attività assegnate; non ne crea."""
    return _per_ruolo(
        user,
        True,
        lambda u: _prima_e_dopo(doc, "project_manager", lambda d: d.get("project_manager") == u),
        lambda u: ptype in _LETTURA
        and bool(doc.name)
        and bool(frappe.db.exists("Task", {"project": doc.name, "_assign": ["like", _assegnata_a(u)]})),
    )


def get_task_permission_query_conditions(user):
    """Task in elenco: il responsabile quelle dei suoi progetti e quelle senza progetto, il Projects
    User quelle assegnate a lui."""
    return _per_ruolo(
        user,
        "",
        lambda u: _dei_progetti_di(u, "`tabTask`.project"),
        lambda u: f"(`tabTask`._assign LIKE {frappe.db.escape(_assegnata_a(u))})",
    )


def _attivita_assegnata(doc, ptype, user):
    """L'attività è già assegnata all'utente in archivio, e lui non la sta spostando di progetto
    (aprirebbe così il progetto di arrivo)."""
    if ptype not in _LETTURA_E_SCRITTURA or not doc.name:
        return False
    salvata = frappe.db.get_value("Task", doc.name, ["_assign", "project"], as_dict=True)
    return (
        bool(salvata)
        and user in json.loads(salvata._assign or "[]")
        and (doc.get("project") or None) == (salvata.project or None)
    )


def has_task_permission(doc, ptype, user):
    """Task: il responsabile quelle dei suoi progetti e quelle senza progetto. Il Projects User apre
    e aggiorna quelle già assegnate a lui; non ne crea, non ne elimina e non le sposta."""
    return _per_ruolo(
        user,
        True,
        lambda u: _prima_e_dopo(doc, "project", lambda d: _responsabile_di(d.get("project"), u)),
        lambda u: _attivita_assegnata(doc, ptype, u),
    )


def check_task_assignment(doc, method=None):
    """
    Hook: ToDo validate.
    Assegnarsi un'attività apre l'attività e il suo progetto, e un ToDo lo può creare chiunque:
    chi lo crea o lo modifica a mano deve già poter aprire quell'attività. Il pulsante «Assegna a»
    (`frappe.desk.form.assign_to`) fa lo stesso controllo e poi salva senza permessi.
    """
    if doc.reference_type == "Task" and doc.reference_name and not doc.flags.ignore_permissions:
        frappe.has_permission("Task", "read", doc=doc.reference_name, throw=True)


def get_timesheet_permission_query_conditions(user):
    """Timesheet in elenco: il responsabile quelli dei suoi progetti e quelli senza progetto, il
    Projects User i propri."""
    return _per_ruolo(
        user,
        "",
        lambda u: _dei_progetti_di(u, "`tabTimesheet`.parent_project"),
        lambda u: f"(`tabTimesheet`.owner = {frappe.db.escape(u)})",
    )


def has_timesheet_permission(doc, ptype, user):
    """Timesheet: il responsabile quelli dei suoi progetti e quelli senza progetto, il Projects
    User i propri (anche nuovi: alla creazione il proprietario è chi lo crea)."""
    return _per_ruolo(
        user,
        True,
        lambda u: _prima_e_dopo(doc, "parent_project", lambda d: _responsabile_di(d.get("parent_project"), u)),
        lambda u: _prima_e_dopo(doc, "owner", lambda d: d.get("owner") == u),
    )


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_project_manager_users(doctype: str, txt: str, searchfield: str, start: int, page_len: int, filters: dict | list | str | None):
    """
    API: Restituisce utenti con ruolo Projects Manager o Projects Supervisor.
    Usato come filtro per il campo project_manager nel form Project.
    """
    frappe.has_permission("Project", "read", throw=True)
    return frappe.db.sql("""
        SELECT DISTINCT u.name, u.full_name
        FROM `tabUser` u
        INNER JOIN `tabHas Role` hr ON hr.parent = u.name
        WHERE hr.role IN ('Projects Manager', 'Projects Supervisor')
            AND u.enabled = 1
            AND u.name NOT IN ('Guest', 'Administrator')
            AND (u.name LIKE %(txt)s OR u.full_name LIKE %(txt)s)
        ORDER BY u.full_name
        LIMIT %(start)s, %(page_len)s
    """, {
        'txt': f'%{txt}%',
        'start': start,
        'page_len': page_len
    })


def get_project_manager_projects(user: str | None = None):
    """
    API: Restituisce la lista dei progetti gestiti dall'utente.
    """
    if not user:
        user = frappe.session.user

    return frappe.get_all(
        "Project",
        filters={"project_manager": user},
        fields=["name", "project_name", "status", "customer", "percent_complete"]
    )


def assign_project_manager(project: str, user: str):
    """
    API: Assegna un Project Manager a un progetto.
    Solo Projects Supervisor può usare questa API.
    """
    if not frappe.has_permission("Project", "write"):
        frappe.throw(_("You don't have permission to modify this project"))

    user_roles = frappe.get_roles()
    if "Projects Supervisor" not in user_roles and "System Manager" not in user_roles:
        frappe.throw(_("Only Projects Supervisor can assign Project Managers"))

    # Verifica che l'utente target abbia il ruolo Projects Manager
    target_roles = frappe.get_roles(user)
    if "Projects Manager" not in target_roles and "Projects Supervisor" not in target_roles:
        frappe.throw(_("User {0} doesn't have the Projects Manager role").format(user))

    doc = frappe.get_doc("Project", project)
    doc.project_manager = user
    doc.save()

    return {"success": True, "message": _("Project Manager assigned successfully")}
