package com.victor.assistant;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import java.util.ArrayList;
import java.util.List;

/**
 * Persistent on-device Cognitive Vault, Rule Store, Notes & Business Ledger.
 */
public class VictorVaultDb extends SQLiteOpenHelper {
    private static final String DB_NAME = "victor_vault.db";
    private static final int DB_VERSION = 1;

    public VictorVaultDb(Context context) {
        super(context, DB_NAME, null, DB_VERSION);
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, title TEXT, content TEXT, tags TEXT, created_at INTEGER)");
        db.execSQL("CREATE TABLE IF NOT EXISTS leads (id INTEGER PRIMARY KEY AUTOINCREMENT, client TEXT, scope TEXT, amount_usd REAL, status TEXT, created_at INTEGER)");
        // Seed initial pipeline ledger entries once
        long now = System.currentTimeMillis();
        ContentValues v1 = new ContentValues();
        v1.put("client", "Apex Digital Marketing");
        v1.put("scope", "Enterprise AI Automation & Mobile Mesh");
        v1.put("amount_usd", 4250.0);
        v1.put("status", "proposal_ready");
        v1.put("created_at", now);
        db.insert("leads", null, v1);

        ContentValues v2 = new ContentValues();
        v2.put("client", "Horizon Tech Labs");
        v2.put("scope", "Multi-MCP Orchestration Pipeline");
        v2.put("amount_usd", 2800.0);
        v2.put("status", "active");
        v2.put("created_at", now);
        db.insert("leads", null, v2);
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
    }

    public long saveItem(String kind, String title, String content, String tags) {
        SQLiteDatabase db = getWritableDatabase();
        ContentValues cv = new ContentValues();
        cv.put("kind", kind);
        cv.put("title", title == null ? "" : title);
        cv.put("content", content == null ? "" : content);
        cv.put("tags", tags == null ? "" : tags);
        cv.put("created_at", System.currentTimeMillis());
        return db.insert("memories", null, cv);
    }

    public List<String> queryItems(String kind, String filter, int limit) {
        List<String> out = new ArrayList<>();
        SQLiteDatabase db = getReadableDatabase();
        String sql = "SELECT id, title, content FROM memories WHERE (? = '' OR kind = ?) AND (? = '' OR title LIKE ? OR content LIKE ? OR tags LIKE ?) ORDER BY id DESC LIMIT ?";
        String q = filter == null ? "" : filter.trim();
        String like = "%" + q + "%";
        String k = kind == null ? "" : kind.trim();
        try (Cursor c = db.rawQuery(sql, new String[]{k, k, q, like, like, like, String.valueOf(Math.max(1, limit))})) {
            while (c.moveToNext()) {
                long id = c.getLong(0);
                String t = c.getString(1);
                String body = c.getString(2);
                out.add("#" + id + (t.isEmpty() ? "" : " [" + t + "]") + ": " + body);
            }
        }
        return out;
    }

    public int countByKind(String kind) {
        SQLiteDatabase db = getReadableDatabase();
        try (Cursor c = db.rawQuery("SELECT COUNT(*) FROM memories WHERE kind = ?", new String[]{kind})) {
            return c.moveToFirst() ? c.getInt(0) : 0;
        }
    }

    public List<String> listLeads() {
        List<String> out = new ArrayList<>();
        SQLiteDatabase db = getReadableDatabase();
        try (Cursor c = db.rawQuery("SELECT client, scope, amount_usd, status FROM leads ORDER BY id DESC LIMIT 12", null)) {
            while (c.moveToNext()) {
                out.add(c.getString(0) + " — $" + Math.round(c.getDouble(2)) + " (" + c.getString(3) + "): " + c.getString(1));
            }
        }
        return out;
    }
}
