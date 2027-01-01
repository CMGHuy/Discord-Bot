package capital.bomeo.dispatcher.envelope;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.entry;

import java.util.Base64;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-36b: charts leave the JSON as bytes, and only charts do.
class ChartParserTest {

    private static final String POINTER = "/posts/1/attachment/png_base64";

    private static String oneChart(String base64) {
        return "{\"posts\":[{},{\"attachment\":{\"png_base64\":\"" + base64 + "\"}}]}";
    }

    private static byte[] withChart(String base64) {
        return EnvelopeCodecTest.mutate(EnvelopeCodecTest.single(),
                root -> ((ObjectNode) root.at("/posts/1/attachment")).put("png_base64", base64));
    }

    @Test
    void theTreeHoldsThePointerAndTheMapTheImage() {
        byte[] json = EnvelopeCodecTest.single();
        byte[] png = Base64.getDecoder().decode(EnvelopeCodec.MAPPER.readTree(json).at(POINTER).stringValue());
        try (var parser = new ChartParser(EnvelopeCodec.MAPPER.createParser(json))) {
            JsonNode tree = EnvelopeCodec.MAPPER.readTree(parser);
            assertThat(tree.at(POINTER).stringValue()).isEqualTo(POINTER);
            assertThat(parser.pngs()).containsExactly(entry(POINTER, png));
        }
    }

    @Test
    void onlyWhitespaceBetweenBase64UnitsIsSkipped() {
        try (var parser = new ChartParser(EnvelopeCodec.MAPPER.createParser(oneChart("AQID\\n AQID")))) {
            EnvelopeCodec.MAPPER.readTree(parser);
            assertThat(parser.pngs()).containsExactly(entry(POINTER, new byte[] {1, 2, 3, 1, 2, 3}));
        }
        for (String broken : List.of("AQ%D", "AQ ID")) {
            try (var parser = new ChartParser(EnvelopeCodec.MAPPER.createParser(oneChart(broken)))) {
                assertThatThrownBy(() -> EnvelopeCodec.MAPPER.readTree(parser)).isInstanceOf(JacksonException.class);
            }
        }
    }

    /// The JDK's decoder refuses a space, so this fails once the codec stops reading through [ChartParser].
    @Test
    void theCodecReadsChartsThroughThisParser() {
        Attachment chart = EnvelopeCodec.decode(withChart("AQID AQID")).posts().getLast().attachment();
        assertThat(chart.png()).containsExactly(1, 2, 3, 1, 2, 3);
    }
}
