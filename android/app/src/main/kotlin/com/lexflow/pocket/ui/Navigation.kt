package com.lexflow.pocket.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import androidx.navigation.NavController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.toRoute
import com.lexflow.pocket.Entry
import com.lexflow.pocket.Graph
import com.lexflow.pocket.PocketApp
import com.lexflow.pocket.ui.draft.DraftRoute
import com.lexflow.pocket.ui.home.HomeRoute
import com.lexflow.pocket.ui.law.ArticleRoute
import com.lexflow.pocket.ui.law.CaseRoute
import com.lexflow.pocket.ui.law.LawRoute
import com.lexflow.pocket.ui.matter.ElementRoute
import com.lexflow.pocket.ui.matter.EvidenceRoute
import com.lexflow.pocket.ui.matter.MatterRoute
import com.lexflow.pocket.ui.matter.OptionRoute
import com.lexflow.pocket.ui.theme.Look
import com.lexflow.pocket.ui.trust.AboutRoute
import com.lexflow.pocket.ui.trust.FeedbackRoute
import com.lexflow.pocket.ui.trust.LedgerRoute
import com.lexflow.pocket.ui.trust.TrustRoute
import com.lexflow.pocket.ui.workbench.WorkbenchRoute
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.serialization.Serializable

/** 应用里的全部页面。 */
sealed interface Page {
    @Serializable
    data class Home(val pick: Boolean = false) : Page

    @Serializable
    data class Matter(val matter: String) : Page

    @Serializable
    data class Option(val matter: String, val option: String) : Page

    @Serializable
    data class Element(val matter: String, val element: String) : Page

    @Serializable
    data class Evidence(val matter: String, val evidence: String) : Page

    @Serializable
    data class Draft(val matter: String, val option: String) : Page

    @Serializable
    data class Workbench(val matter: String?, val code: String? = null) : Page

    @Serializable
    data object Law : Page

    @Serializable
    data class Article(val id: String) : Page

    @Serializable
    data class Case(val id: String) : Page

    @Serializable
    data object Trust : Page

    @Serializable
    data object Ledger : Page

    @Serializable
    data object About : Page

    @Serializable
    data object Feedback : Page
}

/** 各页面共用的东西：去哪里、怎么回来、底部弹一句话。 */
class Frame(val app: PocketApp, private val controller: NavController, val messages: SnackbarHostState) {
    val graph: Graph by app::graph

    fun go(page: Page) = controller.navigate(page)

    fun back() {
        controller.popBackStack()
    }

    /** 回到事项页，中间的步骤都关掉。 */
    fun backTo(matter: String) {
        if (!controller.popBackStack(Page.Matter(matter), inclusive = false) && !controller.popBackStack<Page.Matter>(inclusive = false)) controller.navigate(Page.Matter(matter))
    }
}

@Composable
inline fun <reified M : ViewModel> model(key: String? = null, noinline create: () -> M): M = viewModel(key = key, factory = viewModelFactory { initializer { create() } })

@Composable
fun PocketNavigation(app: PocketApp, entry: MutableStateFlow<Entry?>) {
    val controller = rememberNavController()
    val frame = remember(controller) { Frame(app, controller, SnackbarHostState()) }
    val opening by entry.collectAsStateWithLifecycle()
    LaunchedEffect(opening) {
        val target = opening ?: return@LaunchedEffect
        when (target) {
            is Entry.OpenMatter -> frame.go(Page.Matter(target.matter))
            is Entry.Pair -> frame.go(Page.Workbench(null, target.code))
            is Entry.Pick -> frame.go(Page.Home(pick = true))
        }
        entry.compareAndSet(target, null) // 只清掉刚去过的，这中间又来的留着
    }
    Box(Modifier.fillMaxSize().background(Look.colors.background).safeDrawingPadding()) {
        NavHost(controller, Page.Home()) {
            composable<Page.Home> { HomeRoute(frame, it.toRoute<Page.Home>().pick) }
            composable<Page.Matter> { MatterRoute(frame, it.toRoute()) }
            composable<Page.Option> { OptionRoute(frame, it.toRoute()) }
            composable<Page.Element> { ElementRoute(frame, it.toRoute()) }
            composable<Page.Evidence> { EvidenceRoute(frame, it.toRoute()) }
            composable<Page.Draft> { DraftRoute(frame, it.toRoute()) }
            composable<Page.Workbench> { WorkbenchRoute(frame, it.toRoute()) }
            composable<Page.Law> { LawRoute(frame) }
            composable<Page.Article> { ArticleRoute(frame, it.toRoute()) }
            composable<Page.Case> { CaseRoute(frame, it.toRoute()) }
            composable<Page.Trust> { TrustRoute(frame) }
            composable<Page.Ledger> { LedgerRoute(frame) }
            composable<Page.About> { AboutRoute(frame) }
            composable<Page.Feedback> { FeedbackRoute(frame) }
        }
        SnackbarHost(frame.messages, Modifier.align(Alignment.BottomCenter))
    }
}
