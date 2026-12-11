package org.davemercer.sensecapweather.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel

/** Settings and its sub-pages (a tiny back stack; the root is the pager). */
enum class Route(val parent: Route?) {
    HOME(null), SETTINGS(HOME), APPEARANCE(SETTINGS), UNITS(SETTINGS), TILE_ORDER(SETTINGS),
    ADD_INDICATOR(SETTINGS), ABOUT(SETTINGS), LICENSES(ABOUT),
}

/**
 * The signed-in app (HomeView.swift): Dashboard, Forecast and Local Forecast as three swipeable
 * pages, with Settings layered on top.
 */
@Composable
fun HomeScreen() {
    val dashboard: DashboardViewModel = viewModel()
    val state by dashboard.state.collectAsStateWithLifecycle()
    var route by rememberSaveable { mutableStateOf(Route.HOME) }
    val pager = rememberPagerState { 3 }
    BackHandler(route != Route.HOME) { route = route.parent ?: Route.HOME }
    val inSettings = route != Route.HOME
    Box(Modifier.fillMaxSize()) {
        // All three pages stay composed (beyondViewportPageCount = 2), and stay composed under
        // Settings, so swiping between them or visiting Settings neither reloads a page nor loses
        // its scroll position. Hidden from accessibility services while Settings covers them.
        HorizontalPager(
            pager,
            beyondViewportPageCount = 2,
            userScrollEnabled = !inSettings,
            modifier = if (inSettings) Modifier.clearAndSetSemantics {} else Modifier,
        ) { page ->
            when (page) {
                0 -> DashboardScreen(dashboard) { route = Route.SETTINGS }
                1 -> ForecastScreen()
                else -> LocalForecastScreen(active = !inSettings && pager.settledPage == 2)
            }
        }
        if (inSettings) {
            // An opaque Surface also stops touches reaching the pager underneath.
            Surface(Modifier.fillMaxSize()) { SettingsNavigation(route, state, onNavigate = { route = it }) }
        }
    }
}
