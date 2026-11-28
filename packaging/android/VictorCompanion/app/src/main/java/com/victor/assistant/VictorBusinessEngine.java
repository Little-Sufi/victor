package com.victor.assistant;

import android.content.Context;

import java.util.List;

/**
 * On-device autonomous business, lead tracking, and daily briefing engine.
 */
public final class VictorBusinessEngine {
    private VictorBusinessEngine() {
    }

    public static String scoutOpportunities(Context ctx) {
        VictorVaultDb db = new VictorVaultDb(ctx);
        List<String> leads = db.listLeads();
        if (leads.isEmpty()) {
            return "Business Pipeline (0 entries recorded). Add a real entry with: add lead <client>: <scope>: <amount_usd>";
        }
        StringBuilder sb = new StringBuilder("Autonomous Business Pipeline (" + leads.size() + " recorded):\n");
        for (String l : leads) {
            sb.append("• ").append(l).append("\n");
        }
        return sb.toString().trim();
    }

    public static String generateDailyBriefing(Context ctx) {
        VictorVaultDb db = new VictorVaultDb(ctx);
        int facts = db.countByKind("fact");
        int rules = db.countByKind("rule");
        int notes = db.countByKind("note");
        return "VICTOR Executive Brief:\n"
                + "• Cognitive Vault: " + facts + " facts, " + rules + " rules, " + notes + " notes\n"
                + "• Active Pipeline: " + db.listLeads().size() + " client engagements\n"
                + "• Notifications Captured: " + VictorNotificationService.getRecentArray().length() + "\n"
                + "• Telemetry: " + VictorAssistantCore.getTelemetry(ctx).toString();
    }
}
