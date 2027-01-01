package capital.bomeo.dispatcher.envelope;

import java.util.HashMap;
import java.util.Map;
import java.util.regex.Pattern;
import tools.jackson.core.JsonParser;
import tools.jackson.core.util.JsonParserDelegate;

/// v276 V276-36b: decodes an envelope's charts while it is being read. The tree holds each chart's own
/// JSON pointer in place of its base64 text, and [#pngs] holds the image under that pointer.
///
/// Read as text, a near-2 MiB envelope takes four times the image's size in character buffers, for each
/// listener at once. That is what ran the heap out under the burst.
final class ChartParser extends JsonParserDelegate {

    private static final String FIELD = "png_base64";
    private static final Pattern CHART = Pattern.compile("/posts/[0-9]+/attachment/" + FIELD);

    private final Map<String, byte[]> pngs = new HashMap<>();

    ChartParser(JsonParser parser) {
        super(parser);
    }

    /// The images read so far, by JSON pointer.
    Map<String, byte[]> pngs() {
        return pngs;
    }

    /// Jackson skips whitespace between a chart's four-character base64 units. Any other foreign character
    /// throws its exception.
    /// An empty chart stays empty text, for the schema.
    @Override
    public String getString() {
        if (!FIELD.equals(currentName())) {
            return super.getString();
        }
        String pointer = streamReadContext().pathAsPointer().toString();
        if (!CHART.matcher(pointer).matches()) {
            return super.getString();
        }
        byte[] png = getBinaryValue();
        pngs.put(pointer, png);
        return png.length == 0 ? "" : pointer;
    }
}
