# What's new in the Analysis Portal

A note for each patch that changes the page, newest first. Help › What's new lists them, and a dot on Help and a
one-time banner under the tabs point to the ones a browser hasn't seen.

Each note: `## YYYY-MM-DD · Title` (60 characters at most), then any of `show:` (the help keys whose cards and rows
read New for 21 days), `quiet: yes` (listed, lighting nothing) and `admin: yes` (for the Admin window alone: listed with
an Admin tag, lighting nothing), then a few sentences. A change to the words alone needs no note. The check
(scripts/helpers/test_help.py) reads this file, and `--release` stamps it once a note is at the top.

## 2026-12-24 · What a sample counts toward
show: an.counts.open
An objective in the R&D suite can now follow this portal: its KPIs read the samples its people analyse. Under each finished analysis a line says which objective the sample counts toward and what it changed, or why it doesn’t count: its cell was built another way than asked, it was tested in another quarter, someone left it out, or it has no cell build stored, with a button to see its details and add one. Click the objective for all its samples in Execution, in a new tab. The values go over by themselves within about a minute of the sample being stored, and so do claims and an admin’s corrections. From the suite, Open in the portal opens a sample here at its details.

## 2026-12-23 · Long durability tests draw quickly in Comparisons
quiet: yes
A long durability test’s curves now load about as fast as a short one’s. To draw a test’s OCV, Comparisons used to read every characterization stored with it, and to read the samples still loading again each time another was added; now it reads only what the chart draws, once. The custom plot’s list of curves is as quick, and opening a long test in Recall no longer holds up everyone else. In the legend, a curve on its way says “loading…”. One the store could not be read for says so, and is tried again automatically, up to three times (on the custom plot, choose x again to retry); it used to say “no plot data” until the page was reloaded. “No plot data” now means that none is stored. An exported image says which curves it does not draw, and why.

## 2026-12-22 · Group the legend in Comparisons
show: cmp.group, cmp.group.colour
Group by, over the legend, puts a chart’s curves under headings: by test stand, who analysed them or run month, by any part of the cell build, with loadings in ranges of 0.05 mg/cm², or by step or conditions. Colour by group gives each group a colour, which it keeps as samples come and go, and its samples shades of it; turn it off and each sample has its own colour, to compare the curves within a group. Rest the pointer on a heading and its curves come forward. Click a group’s name to type your own, as with a sample’s; ↺ puts the stored one back. A heading folds its group, hides or removes its curves, and can be dragged to another place. It works on every chart type, the custom plot too; a fuel cell’s durability test, drawn whole, has no step or conditions to group by. A saved view keeps the groups and their names, the exported image has the headings, and the workbook has a Group column with what is stored beside it. In the legend, a curve with no stored values no longer takes the height of three.

## 2026-12-22 · Loading ranges in the Cell build filter
quiet: yes
Under Cell build in Recall and in Comparisons, the anode’s and the cathode’s loadings are listed in ranges of 0.05 mg/cm², each with how many samples are in it, rather than one by one. A range includes its first number, not its last: a loading of 0.40 is in 0.40–0.45. Ranges ticked side by side read as one, and the search takes a loading (0.4) or a range of your own (0.35-0.45). A sample’s own loading still reads as it was entered, in the Cell build column and in its details.

## 2026-12-22 · Sample details in Recall and Comparisons
show: rc.details, cmp.details
Recall has a Cell build column, and Comparisons shows each sample’s build under its name. Details, or the ⓘ beside a name, opens the sample’s details: its stand, area, dates and who analysed it, what its cell was built from, and its key values, each at its best step, with where that was measured and its range over the steps. A durability test is shown whole: a fuel cell’s hours to death, or so far, what its OCV started at and lost, and its crossover and short at the end; an electrolyzer’s degradation rate, and its voltage at the start and the end. From there, open its run, start a new analysis, download its workbook, or edit its build in Admin.

## 2026-12-22 · Filter by cell build in Recall and Comparisons
show: rc.build, cmp.build
Cell build, beside Stand in Recall and in Comparisons’ Add curves bar, filters samples by what their cells were built from: the base membrane and its lot, and each side’s layer, type, lot, catalyst tape and its lot, and loading. Pick a field in its table and tick what to show, or search for a lot, type or tape in every field at once. Each value says how many samples have it under the other filters. Samples with no build stored are under Not recorded; Admin › Cell build adds theirs. A GDE or PTE takes no tape, so its tape reads None with a GDE or PTE. The lists that open under a filter are no longer cut off in Comparisons when few samples are listed.

## 2026-12-21 · Cell builds of stored samples, in Admin
show: adm.pane.build
admin: yes
Admin › Cell build adds or edits what stored samples’ cells were built from, in the Analysis form’s own table. Tick one sample to edit its build, or several to set the same details on all of them: only what you change is written, and each keeps the rest of its own. An edit counts as the sample’s newest build, as a run with Change does: the Analysis form keeps it for the next run, until one records another. A fuel cell’s cathode loading stays what its analyses were run with.

## 2026-12-21 · Cell build on the Analysis form
show: an.build.layer, an.build.change
The four scripts’ forms open with the sample (its name, area, and stand or cell), then its cell build: the base membrane and its lot, and a table of the anode and the cathode, each a GDL or a GDE (an electrolyzer anode a PTL or a PTE) with its type, lot, catalyst tape and its lot, and loading. A stored sample keeps its build as stored, folded to one line, until Change opens it; where a fuel cell’s build has no loading, the one its run will use stays in sight. A new sample is asked for its build once, with its stand on a fuel-cell form, and after its run the table empties for the next sample. With Multi-Sample's shared parameters the build goes to the new samples only. Each field suggests what other samples were built from.

## 2026-12-17 · Fuel-cell rebuild in Admin
show: adm.pane.fc
admin: yes
Admin › Fuel cell rebuilds fuel-cell entries from what their records already hold, as analysing them again would: break-ins stored before today gain their j_max, V @ j_max and Duration in Recall, Comparisons and Trends, and a sample stored before December 9 under a name like 261210_CT9_Q4_BOL gets each plot back under its own step. A backup downloads before anything is written.

## 2026-12-17 · Activation in Comparisons
show: cmp.type.act, cmp.ajoin, cmp.ahold
Comparisons’ Activation overlays break-ins: each step’s current density above its cell voltage, against hours, a sample’s steps joined end to end, and Held at draws the current at one held voltage. Each step’s j_max, V @ j_max and Duration are in its legend row, in Recall’s columns and in Trends, where a sample shows its larger j_max, the voltage of that one, and its steps’ durations together. Export draws both panels in hours.

## 2026-12-09 · Sample names like 261210_CT9_Q4 keep each step
Each plot is filed under its own file's step, not one read from the sample's name: a sample named 261210_CT9_Q4_BOL filed every plot under q4, and a run with no sample name every plot under its first file's step. A sample stored before is set right the next time anything is analysed for it.

## 2026-12-09 · Electrode cleaning in Full Analysis and FC Durability
show: cmp.type.clean
Full Analysis and FC Durability analyse each electrode cleaning CV: its final ECSA, the cycle it settled by, and how far its double layer fell, in Recall’s columns and in Trends. Comparisons’ Electrode cleaning overlays samples’ final cycles, or their H_UPD charge against cycle, and FC Durability’s ECSA plot adds the cleaning’s roughness factor.

## 2026-12-09 · Sort and filter by who analysed a sample
show: rc.by, cmp.by, tr.by
Analysed by, in Recall, Comparisons and Trends, lists who analysed or claimed each sample: tick yourself, colleagues or Not recorded. Recall has an Analysed by column to sort by, and the lists of samples to add sort by name or by who. Only samples I analysed is now Me in Analysed by.

## 2026-12-08 · Help, and buttons that describe themselves
show: top.help, an.script.about
Rest the pointer on a button to see what it does and why it’s off. Help, beside Admin, opens on the tab you’re on, with its guides, what’s new and what the portal can do; About this script, beside Script, opens it at the script chosen.

## 2026-12-08 · Start a new analysis from a past sample
show: an.past, an.past.pick, rc.rd.new, rc.claim, rc.rd.mine
Sample Name finds past samples as you type, and Recall’s New analysis from this sample opens Analysis with its settings filled. Claim past samples marks the ones you ran before the portal recorded who.

## 2026-12-07 · Duplicates, rebuilt
show: adm.pane.dup
admin: yes
quiet: yes
Admin › Duplicates also finds near misses, shows two samples side by side, and merges many groups at once after you’ve reviewed what will be written.

## 2026-12-04 · Steps past z
Steps za to zz and zza to zzz read like a to z: Full Analysis, FC Durability and Identify Folders keep each as its own step. Runs stored before keep their steps until they’re run again.

## 2026-12-04 · Room for long sample names
In Comparisons and Trends, drag the sample-name column wider; long names wrap in the legend.

## 2026-12-04 · Every FC durability measurement
FC Durability stores every characterization’s plot and key values, labelled by its hold hours, so Recall and the durability charts show each one.

## 2026-12-03 · Signing in
show: top.signout
The portal asks who you are, with your Hub email and PIN, once in each browser. Your name shows in the header, beside Sign out.

## 2026-11-20 · Corrected crossover and shorting resistance
H₂ Crossover and Full Analysis report the corrected crossover current and the shorting resistance, and Recall shows both.

## 2026-11-09 · Dismiss a false death
show: adm.pane.deaths
Admin › Deaths dismisses an OCV death the cell didn’t cause, such as a gas supply running out. Recall marks the dismissed death on its plot.

## 2026-11-05 · A logarithmic x axis on the custom plot
show: cmp.cp.xscale
The custom plot’s x axis can be logarithmic, with 0 h points kept at its left edge.

## 2026-11-04 · OCV loss and decay rate
show: cmp.type.docv
Durability — OCV gives each curve’s OCV loss and decay rate, from its bins.

## 2026-11-04 · Polarization curve export fixed
quiet: yes
Export PNG + xlsx on Polarization curve writes every curve’s data again.
