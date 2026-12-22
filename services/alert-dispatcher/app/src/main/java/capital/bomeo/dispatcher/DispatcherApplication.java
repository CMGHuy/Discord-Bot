package capital.bomeo.dispatcher;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/// The alert dispatcher: posts `alerts.v1` envelopes to Discord and projects
/// `plan-events.v1` and `delivery-results.v1`. Postgres stays the truth.
@SpringBootApplication
public class DispatcherApplication {

    public static void main(String[] args) {
        SpringApplication.run(DispatcherApplication.class, args);
    }
}
