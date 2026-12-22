package capital.bomeo.dispatcher.streams;

import io.micrometer.core.instrument.Counter;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.function.BiPredicate;
import org.apache.kafka.streams.processor.PunctuationType;
import org.apache.kafka.streams.processor.api.Processor;
import org.apache.kafka.streams.processor.api.ProcessorContext;
import org.apache.kafka.streams.processor.api.Record;
import org.apache.kafka.streams.state.KeyValueIterator;
import org.apache.kafka.streams.state.KeyValueStore;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/// v276: folds plan events into `plan-state-store` and forwards each change.
///
/// A plan ended more than 7 d ago is evicted with a tombstone. Its id stays in `ended-plan-ids` for
/// 30 d (the event topic's retention), so a late event never resurrects a partial state.
public final class PlanStateProcessor implements Processor<String, PlanEvent, String, PlanState> {

    public static final String STORE = "plan-state-store";
    static final String ENDED_STORE = "ended-plan-ids";
    static final Duration PUNCTUATE_EVERY = Duration.ofMinutes(10);
    static final Duration EVICT_AFTER = Duration.ofDays(7);
    static final Duration GUARD_FOR = Duration.ofDays(30);

    private static final Logger LOG = LoggerFactory.getLogger(PlanStateProcessor.class);

    private final Counter lateEventsDropped;
    private ProcessorContext<String, PlanState> context;
    private KeyValueStore<String, PlanState> states;
    private KeyValueStore<String, Long> endedIds;

    PlanStateProcessor(Counter lateEventsDropped) {
        this.lateEventsDropped = lateEventsDropped;
    }

    @Override
    public void init(ProcessorContext<String, PlanState> context) {
        this.context = context;
        this.states = context.getStateStore(STORE);
        this.endedIds = context.getStateStore(ENDED_STORE);
        context.schedule(PUNCTUATE_EVERY, PunctuationType.WALL_CLOCK_TIME, this::evict);
    }

    @Override
    public void process(Record<String, PlanEvent> record) {
        PlanEvent event = record.value();
        String id = event.planId();
        if (id == null) {
            return;
        }
        if (endedIds.get(id) != null) {
            lateEventsDropped.increment();
            LOG.info("late plan event dropped plan={} type={}", id, event.type());
            return;
        }
        PlanState state = states.get(id);
        PlanState next;
        try {
            next = merge(state, id, event);
        } catch (IllegalArgumentException e) {
            LOG.warn("plan event dropped plan={} cause={}", id, e.getMessage());
            return;
        }
        if (!next.equals(state)) {
            states.put(id, next);
            context.forward(record.withKey(id).withValue(next));
        }
    }

    private static PlanState merge(PlanState state, String id, PlanEvent event) {
        if (state != null) {
            return state.apply(event);
        }
        return event instanceof PlanEvent.PlanCreated created
                ? new PlanState(created)
                : PlanState.unseen(id).apply(event);
    }

    /// Evicts long-ended plans, then forgets guard entries the event topic can no longer replay.
    void evict(long nowMs) {
        Instant evictBefore = Instant.ofEpochMilli(nowMs).minus(EVICT_AFTER);
        for (String id : keysWhere(states, (_, state) -> state.ended() && state.endedAt().isBefore(evictBefore))) {
            states.delete(id);
            endedIds.put(id, nowMs);
            context.forward(new Record<>(id, null, nowMs));
        }
        long forgetBefore = nowMs - GUARD_FOR.toMillis();
        keysWhere(endedIds, (_, evictedAt) -> evictedAt < forgetBefore).forEach(endedIds::delete);
    }

    /// Collected from a closed iterator, so the caller can delete while walking the result.
    private static <V> List<String> keysWhere(KeyValueStore<String, V> store, BiPredicate<String, V> matches) {
        List<String> keys = new ArrayList<>();
        try (KeyValueIterator<String, V> entries = store.all()) {
            entries.forEachRemaining(entry -> {
                if (matches.test(entry.key, entry.value)) {
                    keys.add(entry.key);
                }
            });
        }
        return keys;
    }
}
