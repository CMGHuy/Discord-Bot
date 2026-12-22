package capital.bomeo.dispatcher.web;

import capital.bomeo.dispatcher.streams.PlanState;
import capital.bomeo.dispatcher.streams.PlanStateProcessor;
import java.util.function.Supplier;
import org.apache.kafka.streams.state.QueryableStoreTypes;
import org.apache.kafka.streams.state.ReadOnlyKeyValueStore;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.ResponseEntity;
import org.springframework.kafka.config.StreamsBuilderFactoryBean;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

/// v276: `GET /plans/{id}/state`, an interactive query over the plan-state store.
@RestController
public class StateController {

    private final Supplier<ReadOnlyKeyValueStore<String, PlanState>> store;

    /// Reads the running topology's store.
    @Autowired
    public StateController(StreamsBuilderFactoryBean streams) {
        this(() -> StoreUnavailableAdvice.store(
                streams, PlanStateProcessor.STORE, QueryableStoreTypes.keyValueStore()));
    }

    StateController(Supplier<ReadOnlyKeyValueStore<String, PlanState>> store) {
        this.store = store;
    }

    /// The plan's current state, or 404 for a plan the topology has not seen.
    @GetMapping("/plans/{id}/state")
    ResponseEntity<PlanState> state(@PathVariable("id") String id) {
        PlanState state = store.get().get(id);
        return state == null ? ResponseEntity.notFound().build() : ResponseEntity.ok(state);
    }
}
