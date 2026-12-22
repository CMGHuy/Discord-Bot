package capital.bomeo.dispatcher.streams;

import static org.junit.jupiter.api.Assertions.*;

import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.InvalidEnvelopeException;
import capital.bomeo.dispatcher.streams.PlanEvent.MarketStatusChanged;
import capital.bomeo.dispatcher.streams.PlanEvent.PlanCancelled;
import capital.bomeo.dispatcher.streams.PlanEvent.PlanCreated;
import capital.bomeo.dispatcher.streams.PlanEvent.PlanEnded;
import capital.bomeo.dispatcher.streams.PlanEvent.TradeClosed;
import java.io.IOException;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-25: plan-event.v1 facts parse into the sealed hierarchy.
class PlanEventCodecTest {

    private static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures", "plan-event");

    static byte[] fixture(String type) throws IOException {
        return Files.readAllBytes(FIXTURES.resolve(type + ".json"));
    }

    /// Exhaustive without `default`: a sixth event type fails compilation here.
    static String describe(PlanEvent event) {
        return switch (event) {
            case PlanCreated c -> "created " + c.ticker();
            case PlanEnded _ -> "ended";
            case PlanCancelled _ -> "cancelled";
            case TradeClosed t -> "closed " + t.outcome();
            case MarketStatusChanged m -> "status " + m.statusKind();
        };
    }

    @ParameterizedTest
    @ValueSource(strings = {"PlanCreated", "PlanEnded", "PlanCancelled", "TradeClosed", "MarketStatusChanged"})
    void everyFixtureDecodesToItsType(String type) throws IOException {
        PlanEvent event = PlanEvent.decode(fixture(type));
        assertEquals(type, event.type());
        assertEquals(type, event.getClass().getSimpleName());
        assertNotNull(event.eventId());
        assertNotNull(event.queuedAt());
        assertFalse(describe(event).isBlank());
    }

    @Test
    void planCreatedCarriesTheFixturePlan() throws IOException {
        PlanCreated created = (PlanCreated) PlanEvent.decode(fixture("PlanCreated"));
        assertEquals("AAPL", created.ticker());
        assertEquals(187.5, created.entry());
        assertEquals(182.0, created.stop());
        assertEquals(List.of(196.0, 204.0), created.targets());
        assertEquals(5.5, created.riskR());
        assertNotNull(created.planId());
    }

    static byte[] withNulls(String type, String... fields) throws IOException {
        ObjectNode root = (ObjectNode) EnvelopeCodec.MAPPER.readTree(fixture(type));
        ObjectNode data = (ObjectNode) root.get("data");
        for (String field : fields) {
            data.putNull(field);
        }
        return EnvelopeCodec.MAPPER.writeValueAsBytes(root);
    }

    @Test
    void nullNumbersDecodeToNullComponents() throws IOException {
        PlanCreated created = (PlanCreated) PlanEvent.decode(withNulls("PlanCreated", "risk_r"));
        assertNull(created.riskR());
        TradeClosed closed = (TradeClosed) PlanEvent.decode(withNulls("TradeClosed", "exit", "realised_r"));
        assertNull(closed.exit());
        assertNull(closed.realisedR());
    }

    @ParameterizedTest
    @CsvSource({"PlanCreated,entry", "PlanCreated,stop", "PlanCreated,targets", "PlanCreated,risk_r",
            "TradeClosed,entry", "TradeClosed,exit", "TradeClosed,realised_r"})
    void aNumberTooLargeForADoubleIsRejectedWithoutQuotingIt(String type, String field) throws IOException {
        BigInteger huge = new BigInteger("7".repeat(400));
        ObjectNode root = (ObjectNode) EnvelopeCodec.MAPPER.readTree(fixture(type));
        ObjectNode data = (ObjectNode) root.get("data");
        if (field.equals("targets")) {
            data.putArray(field).add(huge);
        } else {
            data.put(field, huge);
        }
        byte[] record = EnvelopeCodec.MAPPER.writeValueAsBytes(root);
        InvalidEnvelopeException e =
                assertThrows(InvalidEnvelopeException.class, () -> PlanEvent.decode(record));
        assertEquals(InvalidEnvelopeException.REASON_SCHEMA, e.reason());
        assertEquals(field + " is out of range", e.getMessage());
        assertNull(e.getCause());
    }

    @Test
    void aStatusChangeHasNoPlan() throws IOException {
        MarketStatusChanged status = (MarketStatusChanged) PlanEvent.decode(fixture("MarketStatusChanged"));
        assertNull(status.planId());
        assertEquals("market_shock", status.statusKind());
        assertFalse(status.state().isEmpty());
    }

    @Test
    void anOrderInstructionOrBrokenJsonIsRejected() throws IOException {
        String created = new String(fixture("PlanCreated"), StandardCharsets.UTF_8);
        byte[] withOrder = created.replaceFirst("\"data\": \\{", "\"data\": {\"order_type\": \"limit\", ")
                .getBytes(StandardCharsets.UTF_8);
        assertEquals(InvalidEnvelopeException.REASON_SCHEMA,
                assertThrows(InvalidEnvelopeException.class, () -> PlanEvent.decode(withOrder)).reason());
        assertEquals(InvalidEnvelopeException.REASON_JSON,
                assertThrows(InvalidEnvelopeException.class,
                        () -> PlanEvent.decode("{".getBytes(StandardCharsets.UTF_8))).reason());
    }
}
