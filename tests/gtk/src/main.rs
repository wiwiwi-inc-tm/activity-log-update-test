use rfd::{AsyncMessageDialog, MessageButtons};

fn main() {
    let result = pollster::block_on(
        AsyncMessageDialog::new()
            .set_title("Update Activity Log")
            .set_description("Your settings, sources and cached activity stay.")
            .set_buttons(MessageButtons::OkCancelCustom("Update and restart".into(), "Not now".into()))
            .show(),
    );
    println!("{result:?}");
}
