package app.tradecortex.data

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SignInCancelTest {

    @Test
    fun closingThePickerIsNotAnError() {
        assertTrue(isUserCancel(null))
        assertTrue(isUserCancel(""))
        assertTrue(isUserCancel("activity is cancelled by the user."))
        assertTrue(isUserCancel("[16] Cancelled by user."))
    }

    @Test
    fun aRefusedSignInIsShown() {
        // Google's answer when the app's signing certificate has no Android OAuth client.
        assertFalse(isUserCancel("[16] Account reauth failed."))
        assertFalse(isUserCancel("[28444] Developer console is not set up correctly."))
    }
}
