export type Source = { fileName:string; text:string };
function sheet(rows: string[][]) {
  return rows
    .map((r) => r.map((v) => v.replace(/[\r\n\t]+/g, " ")).join("\t"))
    .join("\n");
}
export async function readSource(f: File): Promise<Source[]> {
  if (f.size > 30 * 1024 * 1024) throw Error("Maximum file size is 30 MB.");
  const ext = f.name.toLowerCase().split(".").pop();
  if (ext === "xlsx") {
    const Excel = (await import("exceljs")).default;
    const book = new Excel.Workbook();
    await book.xlsx.load(await f.arrayBuffer());
    const sheets: Source[] = [];
    for (const ws of book.worksheets.filter((w) => w.state === "visible")) {
      if (ws.rowCount > 10000 || ws.columnCount > 500)
        throw Error("Export only the relevant data range as CSV.");
      const rows: string[][] = [];
      ws.eachRow((row) => {
        const line: string[] = [];
        row.eachCell({ includeEmpty: true }, (cell) => {
          line.push(cell.text);
        });
        rows.push(line);
      });
      const text = sheet(rows);
      if (text.trim()) sheets.push({fileName:`${ws.name} · ${f.name}`.slice(0,255),text});
    }
    if (!sheets.length) throw Error("No visible worksheet with data.");
    return sheets;
  }
  let text = "";
  if (ext === "pdf") {
    const pdf = await import("pdfjs-dist");
    pdf.GlobalWorkerOptions.workerSrc = (
      await import("pdfjs-dist/build/pdf.worker.min.mjs?url")
    ).default;
    const task = pdf.getDocument({
      data: await f.arrayBuffer(),
    });
    try {
      const doc = await task.promise;
      if (doc.numPages > 250)
        throw Error("Select a PDF with 250 pages or fewer.");
      for (let i = 1; i <= doc.numPages; i++) {
        const page = await doc.getPage(i);
        const data = await page.getTextContent();
        for (const item of data.items)
          if ("str" in item) text += item.str + (item.hasEOL ? "\n" : " ");
        text += "\n";
        page.cleanup();
      }
    } finally {
      await task.destroy();
    }
  } else if (ext === "csv" || ext === "tsv") {
    const Papa = (await import("papaparse")).default;
    const data = Papa.parse<string[]>(await f.text(), {
      skipEmptyLines: "greedy",
      delimiter: ext === "tsv" ? "\t" : "",
    });
    if (data.errors.some((e) => e.type === "Quotes"))
      throw Error("Check unmatched quotes in the file.");
    text = sheet(data.data);
  } else if (ext === "txt") text = await f.text();
  else throw Error("Use PDF, XLSX, CSV, TSV or TXT.");
  if (text.trim().length < 5)
    throw Error("No readable text. Run OCR on scans first.");
  return [{fileName:f.name.slice(0,255),text}];
}
