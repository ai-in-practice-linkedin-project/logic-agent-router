# ADR-0012: Files for a limited number of runs at once; a database for many

- **Status:** Accepted by the owner on 2026-12-25
- **Kind:** strategic decision

## Context
The register and the conversations are two files that the script only adds to (ADR-0009, ADR-0011). A command reads
the file of conversations from its end, back to the start of its run, so one step reads what all runs have added
since that run started. This grows with the number of runs that are open at the same time: about 3 MB for 10 runs,
about 30 MB for 100, about 3 GB for 10 000 (estimates from two recorded runs of about 0.3 MB each). A database with
an index on the run id fetches one run directly, whatever the number of runs.

## Decision
Strategic decisions of the owner. Each has its reason.

1. The files stay.
   **Why:** with the limited number of processes that use the router at the same time on one computer, the load on
   disk and memory is marginal.
2. Use by many processes at once requires a move to a database.
   **Why:** one step reads what all runs have added since its own run started, and that grows with the number of
   open runs, to about 3 GB for 10 000. A database with an index on the run id fetches one run directly.
3. The file of conversations is read in pieces of 64 KB.
   **Why:** a piece of that size holds enough lines for a step to need few reads. Measured on two recorded runs,
   one piece holds 4 to 6 whole lines in the typical case and between 1 and 9 in all cases (a text for an agent has
   about 16 KB, an answer about 3 KB), so a whole run takes about five reads. The size is not a window that the
   lines of a run must fit into: the script reads as many pieces as it needs.

## Consequences
The layout of a line (run, step, k, sender, addressee, text) is the layout of a row of a table, so a later move to
a database changes the code of the record and not the router. A database file cannot be protected the way the two
files are, by the right to read and to add only; a database for many processes therefore means a database server
with an account of its own, which is not built at this stage.
