package uk.daykeep.app;

import android.app.Application;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;
import android.os.Build;

import androidx.work.BackoffPolicy;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.ExistingWorkPolicy;
import androidx.work.OneTimeWorkRequest;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;

import java.util.concurrent.TimeUnit;

/** App-scoped work scheduling; background reminders do not need an Activity. */
public final class DaykeepApp extends Application {
    public static final String CHANNEL_ID = "general";
    public static final String PERIODIC_WORK = "daykeep-periodic-check";
    private static volatile DaykeepApp instance;

    public static Context applicationContext() {
        DaykeepApp current = instance;
        if (current == null) throw new IllegalStateException("Daykeep has not started.");
        return current.getApplicationContext();
    }

    @Override public void onCreate() {
        super.onCreate();
        instance = this;
        ensureNotificationChannel(this);
        scheduleBackground(this);
    }

    public static void ensureNotificationChannel(Context context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager manager = context.getSystemService(NotificationManager.class);
            if (manager != null) {
                NotificationChannel channel = new NotificationChannel(
                        CHANNEL_ID, "Reminders and opportunities", NotificationManager.IMPORTANCE_DEFAULT);
                channel.setDescription("Bills, return deadlines, renewals and matching watched pages.");
                channel.enableVibration(true);
                channel.setShowBadge(true);
                manager.createNotificationChannel(channel);
            }
        }
    }

    public static void scheduleBackground(Context context) {
        // Deliberately no network constraint: local due reminders must still run
        // offline. Website checks handle connectivity and retry independently.
        PeriodicWorkRequest request = new PeriodicWorkRequest.Builder(
                DaykeepWorker.class, 15, TimeUnit.MINUTES)
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.MINUTES)
                .addTag(PERIODIC_WORK)
                .build();
        WorkManager.getInstance(context.getApplicationContext()).enqueueUniquePeriodicWork(
                PERIODIC_WORK, ExistingPeriodicWorkPolicy.KEEP, request);
    }

    public static void scheduleFollowup(Context context, String itemId, String until) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (manager != null) {
            for (android.service.notification.StatusBarNotification notice : manager.getActiveNotifications()) {
                if (itemId.equals(notice.getNotification().extras.getString("daykeep_item")))
                    manager.cancel(notice.getTag(),notice.getId());
            }
        }
        long delay = Math.max(0, java.time.Instant.parse(until).toEpochMilli() - System.currentTimeMillis());
        OneTimeWorkRequest work = new OneTimeWorkRequest.Builder(DaykeepWorker.class)
                .setInitialDelay(delay, TimeUnit.MILLISECONDS).build();
        WorkManager.getInstance(context.getApplicationContext()).enqueueUniqueWork(
                "daykeep-followup-" + itemId, ExistingWorkPolicy.REPLACE, work);
    }

    /** Called after opening the app or granting notification permission. */
    public static void checkSoon(Context context) {
        OneTimeWorkRequest request = new OneTimeWorkRequest.Builder(DaykeepWorker.class)
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
                .build();
        WorkManager.getInstance(context.getApplicationContext()).enqueueUniqueWork(
                "daykeep-check-soon", ExistingWorkPolicy.KEEP, request);
    }
}
