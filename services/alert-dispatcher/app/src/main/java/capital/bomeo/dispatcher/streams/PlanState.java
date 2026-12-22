package capital.bomeo.dispatcher.streams;

import java.time.Instant;
import java.util.List;
import java.util.Objects;
import tools.jackson.databind.PropertyNamingStrategies;
import tools.jackson.databind.annotation.JsonNaming;

/// v276: a plan's latest facts, projected from `plan-events.v1`. Display data only; Postgres stays the truth.
///
/// Creation fields are null (`targets` empty) until the plan's `PlanCreated` is seen, and end fields are
/// null while it is open.
@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
public record PlanState(String planId, String ticker, String direction, String strategy, Double entry,
        Double stop, List<Double> targets, Double initialRisk, String horizon, Instant analysedAt,
        Instant createdAt, Status status, String reason, String outcome, Double exit, Double realisedR,
        Instant endedAt, String lastEventId) {

    /// Where a plan is in its life.
    public enum Status { OPEN, CLOSED, CANCELLED }

    /// Requires an id and a status, and takes an unmodifiable copy of the targets.
    public PlanState {
        Objects.requireNonNull(planId, "planId");
        Objects.requireNonNull(status, "status");
        targets = targets == null ? List.of() : List.copyOf(targets);
    }

    /// A new plan from its creation event. JEP 513: the argument is validated and the initial risk is
    /// derived in statements before delegating, so no half-built state ever exists.
    public PlanState(PlanEvent.PlanCreated created) {
        Objects.requireNonNull(created, "created");
        if (!Double.isFinite(created.entry()) || !Double.isFinite(created.stop())) {
            throw new IllegalArgumentException("entry and stop must be finite");
        }
        double initialRisk = Math.abs(created.entry() - created.stop());
        if (initialRisk == 0.0) {
            throw new IllegalArgumentException("entry equals stop: no initial risk");
        }
        this(created.planId(), created.ticker(), created.direction(), created.strategy(),
                created.entry(), created.stop(), created.targets(), initialRisk, created.horizon(),
                created.analysedAt(), created.queuedAt(), Status.OPEN, null, null, null, null, null,
                created.eventId());
    }

    /// A plan known only by its id, for an end event that outran its creation.
    public static PlanState unseen(String planId) {
        return new PlanState(planId, null, null, null, null, null, List.of(), null, null, null, null,
                Status.OPEN, null, null, null, null, null, null);
    }

    /// True once a terminal event has been applied.
    public boolean ended() {
        return status != Status.OPEN;
    }

    /// Merges one fact. Every rule is idempotent: an event that adds nothing returns `this`.
    public PlanState apply(PlanEvent event) {
        return switch (event) {
            case PlanEvent.PlanCreated created -> withCreation(created);
            case PlanEvent.PlanEnded end -> withEnding(Ending.of(end));
            case PlanEvent.PlanCancelled cancelled -> withEnding(Ending.of(cancelled));
            case PlanEvent.TradeClosed closed -> withEnding(Ending.of(closed));
            case PlanEvent.MarketStatusChanged _ -> this;
        };
    }

    /// Takes the creation fields, keeping the end fields of a plan that has already ended.
    private PlanState withCreation(PlanEvent.PlanCreated created) {
        if (createdAt != null) {
            return this;
        }
        PlanState fresh = new PlanState(created);
        if (!ended()) {
            return fresh;
        }
        return new PlanState(fresh.planId, fresh.ticker, fresh.direction, fresh.strategy, fresh.entry,
                fresh.stop, fresh.targets, fresh.initialRisk, fresh.horizon, fresh.analysedAt,
                fresh.createdAt, status, reason, outcome, exit, realisedR, endedAt, fresh.lastEventId);
    }

    /// The first terminal event sets the status and end time; a later one only fills gaps.
    private PlanState withEnding(Ending end) {
        PlanState merged = new PlanState(planId, first(ticker, end.ticker), first(direction, end.direction),
                strategy, first(entry, end.entry), stop, targets, initialRisk, horizon, analysedAt,
                createdAt, ended() ? status : end.status, first(reason, end.reason),
                first(outcome, end.outcome), first(exit, end.exit), first(realisedR, end.realisedR),
                first(endedAt, end.at), lastEventId);
        return merged.equals(this) ? this : merged.withLastEventId(end.eventId);
    }

    private PlanState withLastEventId(String eventId) {
        return new PlanState(planId, ticker, direction, strategy, entry, stop, targets, initialRisk,
                horizon, analysedAt, createdAt, status, reason, outcome, exit, realisedR, endedAt, eventId);
    }

    private static <T> T first(T known, T offered) {
        return known != null ? known : offered;
    }

    /// What one terminal event says, in one shape for all three kinds.
    private record Ending(String eventId, Status status, Instant at, String reason, String ticker,
            String direction, Double entry, String outcome, Double exit, Double realisedR) {

        static Ending of(PlanEvent.PlanEnded end) {
            return new Ending(end.eventId(), Status.CLOSED, end.queuedAt(), end.reason(),
                    null, null, null, null, null, null);
        }

        static Ending of(PlanEvent.PlanCancelled cancelled) {
            return new Ending(cancelled.eventId(), Status.CANCELLED, cancelled.queuedAt(), cancelled.reason(),
                    null, null, null, null, null, null);
        }

        static Ending of(PlanEvent.TradeClosed closed) {
            return new Ending(closed.eventId(), Status.CLOSED, closed.queuedAt(), null, closed.ticker(),
                    closed.direction(), closed.entry(), closed.outcome(), closed.exit(), closed.realisedR());
        }
    }
}
