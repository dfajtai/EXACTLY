using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using Microsoft.CodeAnalysis.Text;
using System.Collections.Generic;
using System.Linq;
using System.Text;

namespace EXACTLY.Generators
{
    [AttributeUsage(AttributeTargets.Field, AllowMultiple = false)]
    public class ThrottledObservablePropertyAttribute : Attribute
    {
        public int ThrottleDuration { get; }

        public ThrottledObservablePropertyAttribute(int milliseconds)
        {
            ThrottleDuration = milliseconds;
        }
    }


    [Generator]
    public class ThrottledObservablePropertyGenerator : ISourceGenerator
    {
        public void Initialize(GeneratorInitializationContext context)
        {
            context.RegisterForSyntaxNotifications(() => new ThrottledObservablePropertySyntaxReceiver());
        }

        public void Execute(GeneratorExecutionContext context)
        {
            if (context.SyntaxReceiver is not ThrottledObservablePropertySyntaxReceiver receiver)
                return;

            foreach (var fieldDeclaration in receiver.CandidateFields)
            {
                var model = context.Compilation.GetSemanticModel(fieldDeclaration.SyntaxTree);
                var fieldSymbol = model.GetDeclaredSymbol(fieldDeclaration.Declaration.Variables.First()) as IFieldSymbol;

                if (fieldSymbol == null)
                    continue;

                var className = fieldSymbol.ContainingType.Name;
                var namespaceName = fieldSymbol.ContainingNamespace.ToDisplayString();
                var fieldName = fieldSymbol.Name;
                var propertyName = fieldName.TrimStart('_');
                var fieldType = fieldSymbol.Type.ToDisplayString();

                var attributeData = fieldSymbol.GetAttributes()
                    .FirstOrDefault(ad => ad.AttributeClass?.Name == "ThrottledObservablePropertyAttribute");

                if (attributeData == null)
                    continue;

                var throttleDuration = (int)attributeData.ConstructorArguments[0].Value;

                var source = GenerateThrottledPropertySource(namespaceName, className, fieldName, propertyName, fieldType, throttleDuration);
                context.AddSource($"{className}_{propertyName}_Throttled.cs", SourceText.From(source, Encoding.UTF8));
            }
        }

        private string GenerateThrottledPropertySource(string namespaceName, string className, string fieldName, string propertyName, string fieldType, int throttleDuration)
        {
            return $@"
            using System;
            using System.Reactive.Linq;
            using System.Reactive.Subjects;
            using CommunityToolkit.Mvvm.ComponentModel;

            namespace {namespaceName}
            {{
                public partial class {className} : ObservableObject
                {{
                    private readonly Subject<{fieldType}> _{propertyName}Subject = new Subject<{fieldType}>();

                    public {className}()
                    {{
                        _{propertyName}Subject
                            .Throttle(TimeSpan.FromMilliseconds({throttleDuration}))
                            .DistinctUntilChanged()
                            .Subscribe(value =>
                            {{
                                {fieldName} = value;
                                OnPropertyChanged(nameof({propertyName}));
                            }});
                    }}

                    partial void On{propertyName}Changed({fieldType} value)
                    {{
                        _{propertyName}Subject.OnNext(value);
                    }}
                }}
            }}
            ";
        }

        class ThrottledObservablePropertySyntaxReceiver : ISyntaxReceiver
        {
            public List<FieldDeclarationSyntax> CandidateFields { get; } = new List<FieldDeclarationSyntax>();

            public void OnVisitSyntaxNode(SyntaxNode syntaxNode)
            {
                if (syntaxNode is FieldDeclarationSyntax fieldDeclaration &&
                    fieldDeclaration.AttributeLists.Count > 0)
                {
                    CandidateFields.Add(fieldDeclaration);
                }
            }
        }
    }
}