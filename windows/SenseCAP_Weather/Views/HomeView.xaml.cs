using System.Windows.Controls;
using SenseCAP_Weather.Support;

namespace SenseCAP_Weather.Views;

/// <summary>The credentialed app's root — see HomeView.xaml's doc comment.</summary>
public partial class HomeView : UserControl
{
    public HomeView()
    {
        InitializeComponent();
        Loc.TranslateTree(this);
    }
}
