package capital.bomeo.dispatcher.envelope;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatIllegalArgumentException;

import org.junit.jupiter.api.Test;

/// v276 V276-36b: an attachment holds its image as bytes and still compares by value.
class AttachmentTest {

    @Test
    void equalImagesAreEqualHoweverTheyWereBuilt() {
        Attachment text = Attachment.ofBase64("a.png", "AQID");
        Attachment bytes = Attachment.ofPng("a.png", new byte[] {1, 2, 3});
        assertThat(text).isEqualTo(bytes).hasSameHashCodeAs(bytes);
        assertThat(text).isNotEqualTo(Attachment.ofBase64("b.png", "AQID"))
                .isNotEqualTo(Attachment.ofBase64("a.png", "AQIE"));
    }

    @Test
    void brokenBase64FailsOnlyWhenTheImageIsRead() {
        Attachment broken = Attachment.ofBase64("a.png", "%%%");
        assertThat(broken).isEqualTo(Attachment.ofBase64("a.png", "%%%"))
                .isNotEqualTo(Attachment.ofBase64("a.png", "%%"));
        assertThatIllegalArgumentException().isThrownBy(broken::png);
    }

    @Test
    void bothPartsAreRequired() {
        assertThatIllegalArgumentException().isThrownBy(() -> Attachment.ofBase64(null, "AQID"));
        assertThatIllegalArgumentException().isThrownBy(() -> Attachment.ofBase64("a.png", null));
        assertThatIllegalArgumentException().isThrownBy(() -> Attachment.ofPng("a.png", null));
    }
}
