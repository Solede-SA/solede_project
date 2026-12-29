def condizioni(filters, colonne):
	"""Il pezzo di WHERE dei filtri a scelta dei rapporti: `colonne` dice per ogni filtro la colonna che restringe.

	I valori non entrano mai nel testo della query: vanno in `filters` sotto `scelta_<filtro>`, e da lì a
	`frappe.db.sql` come parametri. Il nome a parte serve ai rapporti che riscrivono `project` o `customer`
	per il dettaglio di una riga.
	"""
	testo = ""
	for filtro, colonna in colonne.items():
		scelta = filters.get(filtro)
		if scelta:
			filters[f"scelta_{filtro}"] = [scelta] if isinstance(scelta, str) else scelta
			testo += f" AND {colonna} IN %(scelta_{filtro})s"
	return testo
