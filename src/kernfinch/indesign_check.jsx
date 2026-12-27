// Kernfinch handoff check. Run from InDesign's Scripts panel on the open copy.
// Numeric coordinates and JSON-encoded destinations are injected into this program.
(function () {
    var proof = __KERNFINCH_PROOF__;
    if (!app.documents.length) {
        alert("Open the prepared Kernfinch document first.");
        return;
    }
    var doc = app.activeDocument, issues = [], stale = [], i, j, k, s, link, source, page;
    function issue(detail) { issues.push(String(detail)); }
    function pageNumber(p) { return p.documentOffset + 1; }
    function count(label, actual, expected) {
        if (actual !== expected) issue(label + " expected " + expected + ", found " + actual);
    }
    doc.recompose();
    count("Pages", doc.pages.length, proof.pages);
    count("Hyperlinks", doc.hyperlinks.length, proof.targets.length);
    count("Bookmarks", doc.bookmarks.length, proof.bookmarks.length);
    count("Picture placements", doc.links.length, proof.pictures);
    for (i = 0; i < doc.fonts.length; i++) {
        if (doc.fonts[i].status !== FontStatus.INSTALLED) issue("Missing or substituted font " + doc.fonts[i].name);
    }
    for (i = 0; i < doc.links.length; i++) {
        if (doc.links[i].status !== LinkStatus.NORMAL) issue("Check linked picture " + doc.links[i].name);
    }
    for (i = 0; i < doc.stories.length; i++) {
        s = doc.stories[i];
        if (s.overflows) issue("Overset story " + s.id + " near " + String(s.contents).slice(-50));
        for (j = 0; j < s.tables.length; j++) {
            var cells = s.tables[j].cells;
            for (k = 0; k < cells.length; k++) {
                if (cells[k].overflows) issue("Overset cell " + cells[k].name + " in story " + s.id);
            }
        }
    }
    for (i = 0; i < proof.bookmarks.length; i++) {
        try {
            var b = doc.bookmarks[i], dest = b.destination;
            page = dest instanceof Page ? dest : dest.destinationPage;
            count("Bookmark " + b.name, pageNumber(page), proof.bookmarks[i]);
        } catch (error) { issue("Unresolved bookmark " + (i + 1)); }
    }
    for (i = 0; i < proof.targets.length; i++) {
        var name = "Kernfinch " + (i + 1);
        try {
            link = doc.hyperlinks.itemByName(name);
            if (!link.isValid) throw Error("Not found");
            source = link.source.sourceText;
            if (typeof proof.targets[i][1] === "string") {
                count(name + " URL", String(link.destination.destinationURL), proof.targets[i][1]);
            } else {
                page = link.destination.destinationPage;
                count(name + " destination", pageNumber(page), proof.targets[i][1]);
            }
            count(name + " source", pageNumber(source.parentTextFrames[0].parentPage), proof.targets[i][0]);
            if (proof.targets[i][2]) {
                var printed = String(source.contents), label = String(page.name);
                if (printed !== label) {
                    issue(name + " shows " + printed + " but points to " + label);
                    if (/^\d+$/.test(printed) && /^\d+$/.test(label)) stale.push([link, label]);
                }
            }
        } catch (error) { issue(name + " could not be checked. " + error); }
    }
    var report = ["Kernfinch / " + doc.name, "Pages " + doc.pages.length,
        "Hyperlinks " + doc.hyperlinks.length, "Bookmarks " + doc.bookmarks.length,
        "Findings " + issues.length].concat(issues).join("\n");
    var summary = report.split("\n").slice(0, 12).join("\n");
    if (issues.length > 8) summary += "\nMore findings in the full report.";
    if (confirm(summary + "\n\nSave a text report of this check?")) {
        var file = File.saveDialog("Save the InDesign check as a new text file");
        if (file && !file.exists && /\.txt$/i.test(file.name)) {
            file.encoding = "UTF-8";
            if (file.open("w")) { file.write(report); file.close(); }
            else alert("Could not write the report.");
        } else if (file) alert("Use a new .txt file name. No file was written.");
    }
    if (stale.length && confirm("Refresh " + stale.length + " numeric references to their current linked pages? Check the destinations first. This changes only the open document. The file will stay unsaved.")) {
        for (i = stale.length - 1; i >= 0; i--) {
            stale[i][0].source.sourceText.contents = stale[i][1];
        }
        doc.recompose();
        alert("Run the check again and review the changed text before saving.");
    }
}());
