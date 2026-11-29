package uk.daykeep.app;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.pdf.PdfRenderer;
import androidx.exifinterface.media.ExifInterface;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.os.SystemClock;

import com.google.android.gms.tasks.Task;
import com.google.android.gms.tasks.Tasks;
import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.text.Text;
import com.google.mlkit.vision.text.TextRecognition;
import com.google.mlkit.vision.text.TextRecognizer;
import com.google.mlkit.vision.text.latin.TextRecognizerOptions;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/** Bundled, on-device Latin-script OCR. Called from a Python background thread. */
public final class NativeOcr {
    private static final int MAX_EDGE = 1800;
    private static final int MAX_PAGES = 3;
    private static final int MAX_CHARACTERS = 200000;
    private static final long MAX_BYTES = 12L * 1024L * 1024L;
    private static final long OCR_BUDGET_MS = 40000;

    private NativeOcr() { }

    public static String extract(String path) throws Exception {
        if (Looper.myLooper() == Looper.getMainLooper()) {
            throw new IllegalStateException("Document recognition must run off the main thread.");
        }
        File file = new File(path).getCanonicalFile();
        File privateDirectory = DaykeepApp.applicationContext().getFilesDir().getCanonicalFile();
        if (!file.getPath().startsWith(privateDirectory.getPath() + File.separator)) {
            throw new IOException("Document is outside Daykeep's private storage.");
        }
        if (!file.isFile() || file.length() > MAX_BYTES) {
            throw new IOException("Document exceeds the supported size.");
        }
        TextRecognizer recognizer = TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS);
        long deadline = SystemClock.elapsedRealtime() + OCR_BUDGET_MS;
        try {
            return isPdf(file) ? recognizePdf(file, recognizer, deadline) : recognizeImage(file, recognizer, deadline);
        } finally {
            recognizer.close();
        }
    }

    private static boolean isPdf(File file) throws IOException {
        try (FileInputStream stream = new FileInputStream(file)) {
            byte[] magic = new byte[5];
            int length = stream.read(magic);
            return length == 5 && magic[0] == '%' && magic[1] == 'P' && magic[2] == 'D' && magic[3] == 'F' && magic[4] == '-';
        }
    }

    private static String recognizePdf(File file, TextRecognizer recognizer, long deadline) throws Exception {
        StringBuilder result = new StringBuilder();
        try (ParcelFileDescriptor descriptor = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
             PdfRenderer renderer = new PdfRenderer(descriptor)) {
            int pages = Math.min(renderer.getPageCount(), MAX_PAGES);
            for (int index = 0; index < pages && result.length() < MAX_CHARACTERS; index++) {
                checkTime(deadline);
                try (PdfRenderer.Page page = renderer.openPage(index)) {
                    int longest = Math.max(page.getWidth(), page.getHeight());
                    if (longest <= 0) throw new IOException("PDF page has invalid dimensions.");
                    float scale = (float) MAX_EDGE / longest;
                    int width = Math.max(1, Math.round(page.getWidth() * scale));
                    int height = Math.max(1, Math.round(page.getHeight() * scale));
                    Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
                    bitmap.eraseColor(Color.WHITE);
                    boolean handedToRecognition = false;
                    try {
                        page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                        handedToRecognition = true;
                        String text = recognize(bitmap, recognizer, deadline);
                        if (result.length() > 0) result.append('\n');
                        result.append(text, 0, Math.min(text.length(), MAX_CHARACTERS - result.length()));
                    } finally {
                        if (!handedToRecognition) bitmap.recycle();
                    }
                }
            }
        }
        return result.toString();
    }

    private static String recognizeImage(File file, TextRecognizer recognizer, long deadline) throws Exception {
        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        BitmapFactory.decodeFile(file.getPath(), bounds);
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0 || (long) bounds.outWidth * bounds.outHeight > 120000000L) {
            throw new IOException("Image dimensions are unsupported.");
        }
        BitmapFactory.Options decode = new BitmapFactory.Options();
        decode.inPreferredConfig = Bitmap.Config.ARGB_8888;
        decode.inSampleSize = 1;
        while (Math.max(bounds.outWidth, bounds.outHeight) / decode.inSampleSize > MAX_EDGE) decode.inSampleSize *= 2;
        Bitmap bitmap = BitmapFactory.decodeFile(file.getPath(), decode);
        if (bitmap == null) throw new IOException("Image could not be decoded.");
        boolean handedToRecognition = false;
        try {
            Matrix transform = orientation(file);
            if (!transform.isIdentity()) {
                Bitmap corrected = Bitmap.createBitmap(bitmap, 0, 0, bitmap.getWidth(), bitmap.getHeight(), transform, true);
                if (corrected != bitmap) {
                    bitmap.recycle();
                    bitmap = corrected;
                }
            }
            handedToRecognition = true;
            return recognize(bitmap, recognizer, deadline);
        } finally {
            if (!handedToRecognition) bitmap.recycle();
        }
    }

    private static Matrix orientation(File file) {
        Matrix transform = new Matrix();
        try {
            int orientation = new ExifInterface(file.getPath()).getAttributeInt(
                    ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
            switch (orientation) {
                case ExifInterface.ORIENTATION_FLIP_HORIZONTAL: transform.setScale(-1, 1); break;
                case ExifInterface.ORIENTATION_ROTATE_180: transform.setRotate(180); break;
                case ExifInterface.ORIENTATION_FLIP_VERTICAL: transform.setScale(1, -1); break;
                case ExifInterface.ORIENTATION_TRANSPOSE: transform.setRotate(90); transform.postScale(-1, 1); break;
                case ExifInterface.ORIENTATION_ROTATE_90: transform.setRotate(90); break;
                case ExifInterface.ORIENTATION_TRANSVERSE: transform.setRotate(270); transform.postScale(-1, 1); break;
                case ExifInterface.ORIENTATION_ROTATE_270: transform.setRotate(270); break;
                default: break;
            }
        } catch (IOException ignored) {
            // Files without EXIF are read in their stored orientation.
        }
        return transform;
    }

    private static String recognize(Bitmap bitmap, TextRecognizer recognizer, long deadline) throws Exception {
        final Task<Text> task;
        try {
            checkTime(deadline);
            task = recognizer.process(InputImage.fromBitmap(bitmap, 0));
        } catch (Exception failure) {
            bitmap.recycle();
            throw failure;
        }
        // A timeout does not cancel an ML Kit Task. Keep its input alive until
        // completion, rather than recycling a bitmap still used by native OCR.
        task.addOnCompleteListener(Runnable::run, completed -> bitmap.recycle());
        Text result = Tasks.await(task, Math.max(1, Math.min(15000,
                deadline - SystemClock.elapsedRealtime())), TimeUnit.MILLISECONDS);
        String text = result.getText();
        return text.length() <= MAX_CHARACTERS ? text : text.substring(0, MAX_CHARACTERS);
    }

    private static void checkTime(long deadline) throws TimeoutException {
        if (SystemClock.elapsedRealtime() >= deadline) throw new TimeoutException("Document recognition timed out.");
    }
}
