package in.milkdrop.mobile;

import org.json.JSONException;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.Consumer;
import javax.net.ssl.HttpsURLConnection;

/** Only the packaged, top-level Milk Drop page may send API messages.
 * The opaque login token stays in process memory and is never returned to JavaScript. */
final class CloudApi {
    private final ExecutorService queue = Executors.newSingleThreadExecutor();
    private String session = "";

    boolean accept(String raw, Consumer<String> reply) {
        if (raw == null || raw.length() > 64_000) return false;
        try {
            JSONObject message = new JSONObject(raw);
            if (!"api".equals(message.optString("type"))) return false;
            int requestId = message.getInt("id");
            JSONObject body = message.getJSONObject("body");
            queue.execute(() -> {
                String result;
                try {
                    result = exchange(body).toString();
                } catch (IOException | JSONException e) {
                    result = "{\"error\":\"Could not connect. Check your internet connection and try again.\"}";
                }
                reply.accept("{\"id\":" + requestId + ",\"result\":" + result + "}");
            });
            return true;
        } catch (JSONException e) { return false; }
    }

    private JSONObject exchange(JSONObject body) throws IOException, JSONException {
        String action = body.getString("op");
        if (session.isEmpty() && "view".equals(action)) return new JSONObject().put("login",true);
        HttpsURLConnection connection = (HttpsURLConnection) new URL(BuildConfig.MILKDROP_API).openConnection();
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setUseCaches(false);
            connection.setConnectTimeout(10000);
            connection.setReadTimeout(25000);
            connection.setRequestMethod("POST");
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setRequestProperty("apikey", BuildConfig.PUBLISHABLE_KEY);
            if (!session.isEmpty()) connection.setRequestProperty("x-milkdrop-session",session);
            connection.setDoOutput(true);
            byte[] request = body.toString().getBytes(StandardCharsets.UTF_8);
            connection.setFixedLengthStreamingMode(request.length);
            try (OutputStream output = connection.getOutputStream()) { output.write(request); }
            int status = connection.getResponseCode();
            if (status >= 300 && status < 400) throw new IOException();
            try (InputStream input = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
                    ByteArrayOutputStream buffer = new ByteArrayOutputStream()) {
                if (input == null) throw new IOException();
                byte[] block = new byte[8192];
                int n;
                while ((n = input.read(block)) != -1) {
                    if (buffer.size() + n > 8_000_000) throw new IOException();
                    buffer.write(block, 0, n);
                }
                JSONObject result = new JSONObject(buffer.toString("UTF-8"));
                if (status >= 400 && !result.has("error")) throw new IOException();
                if ("login".equals(action) && result.has("session")) session = result.getString("session");
                result.remove("session");
                if (result.optBoolean("login")) session = "";
                return result;
            }
        } finally {
            connection.disconnect();
            if ("logout".equals(action)) session = "";
        }
    }

    void close() { queue.shutdownNow(); }
}
