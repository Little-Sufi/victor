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
    private static final int DB_VERSION = 2;

    public VictorVaultDb(Context context) {
        super(context, DB_NAME, null, DB_VERSION);
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, title TEXT, content TEXT, tags TEXT, created_at INTEGER)");
        db.execSQL("CREATE TABLE IF NOT EXISTS leads (id INTEGER PRIMARY KEY AUTOINCREMENT, client TEXT, scope TEXT, amount_usd REAL, status TEXT, created_at INTEGER)");
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        if (oldVersion < 2) {
            db.execSQL("DELETE FROM leads WHERE client IN ('Apex Digital Marketing', 'Horizon Tech Labs')");
        }
    }

    public long addLead(String client, String scope, double amountUsd, String status) {
        SQLiteDatabase db = getWritableDatabase();
        ContentValues cv = new ContentValues();
        cv.put("client", client == null ? "" : client.trim());
        cv.put("scope", scope == null ? "" : scope.trim());
        cv.put("amount_usd", Math.max(0.0, amountUsd));
        cv.put("status", status == null || status.trim().isEmpty() ? "active" : status.trim());
        cv.put("created_at", System.currentTimeMillis());
        return db.insert("leads", null, cv);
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
