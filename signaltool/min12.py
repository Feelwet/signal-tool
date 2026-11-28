"""UxBot 28.11 (runde 4, U3): minst 12 px på hele siden. Siste ord i kaskaden for tekst som eldre regler la under 12 px
(Tickere: Data-brikken, poengnotatet og ⓘ). Bare skriftstørrelse og linjehøyde; ingen farger, tekster eller layout endres."""

CSS = (".ri.ri-c{font-size:12px}"
       ".dchip,#tf-table .tk .dchip,#tf-table tr.rowlink .tn .tk .fchip,#tf-table tr.rowlink .tn .tk .dchip{font-size:12px!important;line-height:16px}"
       ".score-note,#tf-table tr.rowlink .rkp-s .score .score-note{font-size:12px!important;line-height:16px!important}"
       ".rsh-t,#tf-table .since-m,#tf-table .since-m .inn-p,#tf-table .since-m .ri.ri-c>.inn-p,#tf-table .since-m .inn-w,#tf-table .since-m .ri.ri-c>.inn-w{font-size:12px;line-height:16px}\n")
