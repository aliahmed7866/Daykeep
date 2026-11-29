package uk.daykeep.app;

import android.Manifest;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.util.Log;

import androidx.annotation.NonNull;
import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;
import androidx.core.content.ContextCompat;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONObject;

/** Periodic local automation, with native notification acknowledgement after delivery. */
public final class DaykeepWorker extends Worker {
    public static final String OPEN_NOTIFICATIONS = "uk.daykeep.app.OPEN_NOTIFICATIONS";

    public DaykeepWorker(@NonNull Context context, @NonNull WorkerParameters parameters) {
        super(context, parameters);
    }

    @NonNull @Override public Result doWork() {
        Context context = getApplicationContext();
        try {
            RuntimeBridge bridge = RuntimeBridge.get(context);
            String snoozeId = getInputData().getString("snooze_id");
            if (snoozeId != null) {
                bridge.initialize();
                String result = bridge.call("snooze_notification",snoozeId).toString();
                if (!"null".equals(result)) {
                    JSONObject item = new JSONObject(result);
                    DaykeepApp.scheduleFollowup(context,item.getString("id"),item.getString("snoozed_until"));
                }
                context.getSystemService(NotificationManager.class).cancel("daykeep:" + snoozeId,0);
                return Result.success();
            }
            bridge.initialize();
            String payload = bridge.call("background_tick").toJava(String.class);
            JSONArray pending = new JSONArray(payload);
            DaykeepApp.ensureNotificationChannel(context);
            if (!canNotify(context)) return Result.success();
            NotificationManagerCompat manager = NotificationManagerCompat.from(context);
            for (int index = 0; index < pending.length() && index < 30; index++) {
                if (isStopped()) return Result.retry();
                JSONObject initial = pending.getJSONObject(index);
                String id = initial.optString("id", "");
                if (id.isEmpty() || initial.optBoolean("read") || initial.optBoolean("native_delivered")) continue;
                // Check the persisted record again because the user can read a
                // notification between collection and native delivery.
                String latest = bridge.call("pending_notification", id).toJava(String.class);
                if ("null".equals(latest)) continue;
                JSONObject note = new JSONObject(latest);
                if (note.optBoolean("read") || note.optBoolean("native_delivered")) continue;
                if (!canNotify(context)) return Result.success();
                Intent open = new Intent(context, MainActivity.class)
                        .setAction(OPEN_NOTIFICATIONS)
                        .setData(Uri.parse("daykeep://notification/" + Uri.encode(id)))
                        .putExtra("daykeep_route", "#notifications")
                        .putExtra("daykeep_notification_id", id)
                        .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                PendingIntent contentIntent = PendingIntent.getActivity(context, 0, open,
                        PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
                String title = truncate(note.optString("title", "Daykeep reminder"), 180);
                String body = truncate(note.optString("body", "Open Daykeep to review."), 4096);
                NotificationCompat.Builder notification = new NotificationCompat.Builder(context, DaykeepApp.CHANNEL_ID)
                        .setSmallIcon(R.drawable.ic_notification)
                        .setContentTitle(title)
                        .setContentText(body)
                        .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
                        .setPriority(NotificationCompat.PRIORITY_DEFAULT)
                        .setCategory(NotificationCompat.CATEGORY_REMINDER)
                        .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
                        .setAutoCancel(true)
                        .setOnlyAlertOnce(true)
                        .setContentIntent(contentIntent);
                if (note.has("due_date") && note.has("item_id")) {
                    android.os.Bundle extras = new android.os.Bundle();
                    extras.putString("daykeep_item", note.getString("item_id"));
                    notification.addExtras(extras);
                    Intent snooze = new Intent(context,SnoozeReceiver.class)
                            .setData(Uri.parse("daykeep://snooze/" + Uri.encode(id)));
                    PendingIntent action = PendingIntent.getBroadcast(context,0,snooze,
                            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
                    notification.addAction(R.drawable.ic_notification,"Snooze 1 hour",action);
                }
                // Stable string tag prevents duplicates after process death
                // between notify and acknowledgement, without hash collisions.
                manager.notify("daykeep:" + id, 0, notification.build());
                bridge.call("ack_notification", id);
            }
            return Result.success();
        } catch (SecurityException denied) {
            // Keep reminders pending when permission changes during delivery.
            return Result.success();
        } catch (Exception failure) {
            // Do not log document contents, mailbox credentials, or page URLs.
            Log.w("DaykeepWorker", "Background check will retry: " + failure.getClass().getSimpleName());
            return Result.retry();
        }
    }

    private static boolean canNotify(Context context) {
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(
                context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return false;
        if (!NotificationManagerCompat.from(context).areNotificationsEnabled()) return false;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager manager = context.getSystemService(NotificationManager.class);
            NotificationChannel channel = manager == null ? null : manager.getNotificationChannel(DaykeepApp.CHANNEL_ID);
            if (channel == null || channel.getImportance() == NotificationManager.IMPORTANCE_NONE) return false;
        }
        return true;
    }

    private static String truncate(String value, int maximum) {
        return value.length() <= maximum ? value : value.substring(0, maximum);
    }
}
