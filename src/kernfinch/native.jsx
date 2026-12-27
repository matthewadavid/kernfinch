// The only document touched by this job is a temporary, invisible IDML copy.
(function () {
    var old = app.scriptPreferences.userInteractionLevel, doc, path = /*PATH*/;
    function inspect(app) {
        /*CHECKS*/
        var fit = [];
        function mark(story) {
            if (!story.textContainers.length) return;
            var f = story.textContainers[0], key = String(f.name);
            if (/^KF-/.test(key)) fit.push(key.slice(3));
        }
        var stories = doc.stories.everyItem().getElements();
        for (i = 0; i < stories.length; i++) {
            var st = stories[i], needsFit = st.overflows;
            // A cell can overset without the containing story overflowing.
            for (var t = 0; !needsFit && t < st.tables.length; t++) {
                var group = st.tables[t].cells.everyItem().overflows;
                for (var r = 0; r < group.length; r++) {
                    if (group[r]) { needsFit = true; break; }
                }
            }
            if (needsFit) mark(st);
        }
        for (i = 0; i < proof.targets.length; i++) {
            try {
                link = doc.hyperlinks.itemByName("Kernfinch " + (i + 1));
                source = link.source.sourceText;
                if (pageNumber(source.parentTextFrames[0].parentPage) !== proof.targets[i][0])
                    mark(source.parentStory);
            } catch (e) { /* Unresolved links remain failures in the report. */ }
        }
        return fit.join(" ") + "\n" + report;
    }
    try {
        app.scriptPreferences.userInteractionLevel = UserInteractionLevels.NEVER_INTERACT;
        doc = app.open(File(path), false);
        var report = inspect({documents:[doc],activeDocument:doc});
        if (/*EXPORT*/) {
            // Adobe's last-used settings can omit links, export a page range or open
            // a viewer. Restore every setting changed here even if the export fails.
            var prefs = app.pdfExportPreferences, saved = {}, key;
            var settings = {includeStructure:true, optimizePDF:false, includeBookmarks:true, includeHyperlinks:true,
                pageRange:PageRange.ALL_PAGES, exportReaderSpreads:false,
                exportAsSinglePages:false, viewPDF:false};
            for (key in settings) saved[key] = prefs[key];
            try {
                prefs.properties = settings;
                doc.exportFile(ExportFormat.PDF_TYPE, File(path.replace(/\.idml$/, ".pdf")), false);
            } finally { prefs.properties = saved; }
        }
        return "KF\t" + app.version + "\t" + report;
    } finally {
        try { if (doc && doc.isValid) doc.close(SaveOptions.NO); }
        finally { app.scriptPreferences.userInteractionLevel = old; }
    }
}());
