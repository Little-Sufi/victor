package com.victor.assistant;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.graphics.pdf.PdfDocument;
import android.os.Environment;

import java.io.File;
import java.io.FileOutputStream;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * Zero-dependency Android native multi-page PDF document publisher.
 */
public final class VictorPdfPublisher {
    private VictorPdfPublisher() {
    }

    public static String publishPdf(Context ctx, String title, String bodyText) {
        String safeName = (title == null ? "Victor_Document" : title.replaceAll("[^a-zA-Z0-9_-]+", "_"))
                .replaceAll("^_+|_+$", "");
        if (safeName.isEmpty()) {
            safeName = "Victor_Document";
        }
        File downloadsDir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS);
        if (downloadsDir == null || (!downloadsDir.exists() && !downloadsDir.mkdirs())) {
            downloadsDir = ctx.getExternalFilesDir(Environment.DIRECTORY_DOCUMENTS);
        }
        if (downloadsDir == null) {
            downloadsDir = ctx.getFilesDir();
        }
        File outFile = new File(downloadsDir, safeName + "_" + System.currentTimeMillis() + ".pdf");

        PdfDocument doc = new PdfDocument();
        try {
            int pageW = 595; // A4 width pts
            int pageH = 842; // A4 height pts
            int margin = 48;
            int maxLineW = pageW - margin * 2;

            Paint titlePaint = new Paint();
            titlePaint.setColor(Color.parseColor("#0F172A"));
            titlePaint.setTextSize(18f);
            titlePaint.setTypeface(Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD));

            Paint metaPaint = new Paint();
            metaPaint.setColor(Color.parseColor("#0369A1"));
            metaPaint.setTextSize(10f);

            Paint bodyPaint = new Paint();
            bodyPaint.setColor(Color.parseColor("#1E293B"));
            bodyPaint.setTextSize(11f);
            bodyPaint.setTypeface(Typeface.create(Typeface.SERIF, Typeface.NORMAL));

            int pageNum = 1;
            PdfDocument.PageInfo info = new PdfDocument.PageInfo.Builder(pageW, pageH, pageNum).create();
            PdfDocument.Page page = doc.startPage(info);
            Canvas canvas = page.getCanvas();
            float y = margin + 12f;

            canvas.drawText(title == null ? "VICTOR Document" : title, margin, y, titlePaint);
            y += 20f;
            String ts = new SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.US).format(new Date());
            canvas.drawText("Generated on Android by VICTOR AI  •  " + ts, margin, y, metaPaint);
            y += 28f;

            String[] paragraphs = (bodyText == null ? "" : bodyText).split("\\r?\\n");
            for (String para : paragraphs) {
                String trimmed = para.trim();
                if (trimmed.isEmpty()) {
                    y += 10f;
                    continue;
                }
                String[] words = trimmed.split("\\s+");
                StringBuilder line = new StringBuilder();
                for (String w : words) {
                    String candidate = line.length() == 0 ? w : line + " " + w;
                    if (bodyPaint.measureText(candidate) > maxLineW) {
                        if (y > pageH - margin) {
                            doc.finishPage(page);
                            pageNum++;
                            page = doc.startPage(new PdfDocument.PageInfo.Builder(pageW, pageH, pageNum).create());
                            canvas = page.getCanvas();
                            y = margin + 12f;
                        }
                        canvas.drawText(line.toString(), margin, y, bodyPaint);
                        y += 16f;
                        line = new StringBuilder(w);
                    } else {
                        line = new StringBuilder(candidate);
                    }
                }
                if (line.length() > 0) {
                    if (y > pageH - margin) {
                        doc.finishPage(page);
                        pageNum++;
                        page = doc.startPage(new PdfDocument.PageInfo.Builder(pageW, pageH, pageNum).create());
                        canvas = page.getCanvas();
                        y = margin + 12f;
                    }
                    canvas.drawText(line.toString(), margin, y, bodyPaint);
                    y += 18f;
                }
            }
            doc.finishPage(page);

            try (FileOutputStream fos = new FileOutputStream(outFile)) {
                doc.writeTo(fos);
            }
            return "Published " + pageNum + "-page PDF (" + outFile.length() + " bytes) at: " + outFile.getAbsolutePath();
        } catch (Exception e) {
            return "PDF generation error: " + e.getMessage();
        } finally {
            doc.close();
        }
    }
}
