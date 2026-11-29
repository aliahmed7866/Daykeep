package uk.daykeep.app;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import androidx.work.Data;
import androidx.work.ExistingWorkPolicy;
import androidx.work.OneTimeWorkRequest;
import androidx.work.WorkManager;

/** Only the app's own notification PendingIntent can invoke this receiver. */
public final class SnoozeReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context context, Intent intent) {
        String id = intent.getData() == null ? null : intent.getData().getLastPathSegment();
        if (id == null || !id.matches("[0-9a-f]{32}")) return;
        Data input = new Data.Builder().putString("snooze_id",id).build();
        OneTimeWorkRequest job = new OneTimeWorkRequest.Builder(DaykeepWorker.class)
                .setInputData(input).build();
        WorkManager.getInstance(context).enqueueUniqueWork("daykeep-snooze-" + id, ExistingWorkPolicy.KEEP,job);
    }
}
