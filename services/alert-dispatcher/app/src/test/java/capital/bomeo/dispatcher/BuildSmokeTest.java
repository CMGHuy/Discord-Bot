package capital.bomeo.dispatcher;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.sourceforge.pmd.PMDConfiguration;
import net.sourceforge.pmd.PmdAnalysis;
import net.sourceforge.pmd.lang.java.JavaLanguageModule;
import net.sourceforge.pmd.reporting.Report;
import net.sourceforge.pmd.reporting.RuleViolation;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/// v276 V276-24: the build itself — Java 25, literal pins, packaged schemas, PMD at 15.
class BuildSmokeTest {

    private static final Path APP = Path.of(System.getProperty("basedir", ".")).toAbsolutePath().normalize();
    private static final Path SVC = APP.getParent();
    private static final Path CONTRACTS = Path.of(System.getProperty("contracts.dir")).toAbsolutePath().normalize();

    @Test
    void runsOnJava25OrLater() {
        assertTrue(Runtime.version().feature() >= 25, Runtime.version().toString());
    }

    @ParameterizedTest
    @ValueSource(strings = {"spring-boot", "kafka", "testcontainers", "wiremock",
            "json-schema-validator", "pmd", "maven-pmd-plugin"})
    void everyVersionIsALiteralPin(String name) throws IOException {
        String pom = Files.readString(SVC.resolve("pom.xml"));
        Matcher m = Pattern.compile("<" + Pattern.quote(name) + "\\.version>([^<]*)<").matcher(pom);
        assertTrue(m.find(), name + ".version missing");
        assertTrue(m.group(1).matches("\\d+(\\.\\d+)+"), name + " is not a literal pin: " + m.group(1));
    }

    @Test
    void theBootParentIsTheSpringBootVersion() throws IOException {
        String pom = Files.readString(SVC.resolve("pom.xml"));
        Matcher parent = Pattern.compile(
                "<parent>\\s*<groupId>org.springframework.boot</groupId>\\s*"
                + "<artifactId>spring-boot-starter-parent</artifactId>\\s*<version>([^<]+)</version>")
                .matcher(pom);
        Matcher prop = Pattern.compile("<spring-boot\\.version>([^<]+)<").matcher(pom);
        assertTrue(parent.find() && prop.find());
        assertEquals("4.2.0", parent.group(1));
        assertEquals(parent.group(1), prop.group(1));
    }

    @ParameterizedTest
    @ValueSource(strings = {"alert-event.v1", "plan-event.v1", "delivery-result.v1"})
    void schemasArePackagedVerbatim(String name) throws IOException {
        try (InputStream in = getClass().getResourceAsStream("/contracts/" + name + ".schema.json")) {
            assertNotNull(in, name + " not on the classpath");
            assertArrayEquals(Files.readAllBytes(CONTRACTS.resolve(name + ".schema.json")), in.readAllBytes());
        }
    }

    @Test
    void pmdReportsAtFifteenAndNotAtFourteen() {
        PMDConfiguration config = new PMDConfiguration();
        config.addRuleSet(SVC.resolve("pmd-ruleset.xml").toString());
        config.setDefaultLanguageVersion(JavaLanguageModule.getInstance().getVersion("25"));
        config.addInputPath(APP.resolve("src/test/java/capital/bomeo/dispatcher/ComplexityFixture.java"));
        try (PmdAnalysis pmd = PmdAnalysis.create(config)) {
            Report report = pmd.performAnalysisAndCollectReport();
            assertEquals(List.of(), report.getProcessingErrors());
            assertEquals(List.of(), report.getConfigurationErrors());
            List<String> hits = report.getViolations().stream()
                    .map(v -> v.getRule().getName() + ":" + v.getAdditionalInfo().get(RuleViolation.METHOD_NAME))
                    .toList();
            assertEquals(List.of("CyclomaticComplexity:atFifteen"), hits);
        }
    }

    @Test
    void theDockerWrapperFailsFastWithLfEndings() throws IOException {
        String script = Files.readString(SVC.resolve("mvn-docker.sh"));
        assertTrue(script.startsWith("#!/usr/bin/env bash\n"));
        assertTrue(Pattern.compile("^set -euo pipefail$", Pattern.MULTILINE).matcher(script).find());
        assertFalse(script.contains("\r"));
    }

    @Test
    void theApplicationIsASpringBootApplication() {
        assertNotNull(DispatcherApplication.class.getAnnotation(SpringBootApplication.class));
    }
}
